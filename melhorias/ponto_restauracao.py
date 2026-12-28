#!/usr/bin/env python3
"""
Pontos de restauração leves de configurações do usuário (SEM sudo).
Salva apenas uma lista fixa de pastas/arquivos de configuração e a lista
de pacotes/flatpaks em texto. Nunca salva documentos, senhas, navegadores
ou chaveiros.

Uso como CLI:
  python3 ponto_restauracao.py criar [--descricao "Antes de mexer"]
  python3 ponto_restauracao.py listar [--json]
  python3 ponto_restauracao.py restaurar <id> [--sim]
  python3 ponto_restauracao.py apagar <id> [--sim]
"""
import argparse
import datetime
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

HOME = os.path.expanduser("~")
PONTOS_ROOT = os.path.join(HOME, ".local", "share", "win11-pontos")
MARKER_NAME = ".win11-ponto"
ESTADO_NAME = "estado.json"
DPKG_FILE = "dpkg.txt"
FLATPAK_FILE = "flatpak.txt"
MAX_PONTOS = 5
MIN_FREE_BYTES = 500 * 1024 * 1024  # 500 MB
CRIADO_POR = "win11-ponto-restauracao"

# Lista fixa e estrita de caminhos relativos ao $HOME
CONFIG_RELS = (
    ".config/xfce4",
    ".config/gtk-3.0",
    ".config/gtk-4.0",
    ".config/Thunar",
    ".config/autostart",
    ".config/mimeapps.list",
    ".config/user-dirs.dirs",
    ".local/share/applications",
)

XFCONF_REL = ".config/xfce4/xfconf/xfce-perchannel-xml"
XFCONF_CHANNELS = (
    "pointers",
    "xsettings",
    "xfwm4",
    "thunar",
    "xfce4-desktop",
    "xfce4-keyboard-shortcuts",
    "xfce4-terminal",
    "xfce4-panel",
    "xfce4-session",
    "xfce4-power-manager",
    "xfce4-notifyd",
)

_ID_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}(?:-\d+)?$")


def _garantir_raiz():
    os.makedirs(PONTOS_ROOT, mode=0o700, exist_ok=True)
    try:
        os.chmod(PONTOS_ROOT, 0o700)
    except OSError:
        pass


def _validar_id(ponto_id):
    pid = str(ponto_id or "").strip()
    if not pid or not _ID_RE.match(pid):
        raise ValueError(f"Identificador de ponto inválido: '{pid}'.")
    return pid


def _caminho_ponto(ponto_id):
    pid = _validar_id(ponto_id)
    path = os.path.join(PONTOS_ROOT, pid)
    if os.path.dirname(os.path.abspath(path)) != os.path.abspath(PONTOS_ROOT):
        raise ValueError("Caminho de ponto inválido.")
    return path


def _ler_marcador(ponto_dir):
    marker_path = os.path.join(ponto_dir, MARKER_NAME)
    if not os.path.isfile(marker_path):
        return None
    try:
        with open(marker_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict) and data.get("criado_por") == CRIADO_POR:
            return data
    except (OSError, ValueError):
        pass
    return None


def _run_cmd(cmd, timeout=20):
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    try:
        r = subprocess.run(
            list(cmd),
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
            shell=False,
            check=False,
        )
        return r.returncode, r.stdout, r.stderr
    except (OSError, subprocess.TimeoutExpired):
        return 1, "", ""


def _espaco_livre_ok():
    _garantir_raiz()
    uso = shutil.disk_usage(PONTOS_ROOT)
    return uso.free >= MIN_FREE_BYTES, uso.free


def _coletar_pacotes_dpkg():
    rc, out, _ = _run_cmd(["dpkg-query", "-W", "-f=${Package}\t${Version}\n"], timeout=30)
    if rc != 0:
        return []
    linhas = [ln.strip() for ln in out.splitlines() if ln.strip()]
    linhas.sort()
    return linhas


def _coletar_flatpaks():
    if not shutil.which("flatpak"):
        return []
    rc, out, _ = _run_cmd(
        ["flatpak", "list", "--app", "--columns=application,version"],
        timeout=30,
    )
    if rc != 0:
        return []
    linhas = [ln.strip() for ln in out.splitlines() if ln.strip()]
    linhas.sort()
    return linhas


def _gerar_id():
    base = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    candidato = base
    n = 1
    while os.path.exists(os.path.join(PONTOS_ROOT, candidato)):
        candidato = f"{base}-{n}"
        n += 1
    return candidato


def _copiar_item(src, dst):
    os.makedirs(os.path.dirname(dst), mode=0o700, exist_ok=True)
    if os.path.isdir(src) and not os.path.islink(src):
        shutil.copytree(src, dst, symlinks=True, ignore_dangling_symlinks=True)
    else:
        shutil.copy2(src, dst, follow_symlinks=False)


def _copiar_por_cima(src, dst):
    # Remove antes: copy2 seguiria um link existente e gravaria fora da pasta
    if os.path.lexists(dst):
        if os.path.isdir(dst) and not os.path.islink(dst):
            shutil.rmtree(dst)
        else:
            os.remove(dst)
    return shutil.copy2(src, dst, follow_symlinks=False)


def _mesclar(src, dst, pular=None):
    """Copia src sobre dst sem apagar o que so existe em dst. Links sao recriados
    como links (copytree com dirs_exist_ok falha quando o link ja existe)."""
    for root, dirs, files in os.walk(src, followlinks=False):
        rel = os.path.relpath(root, src)
        rel = "" if rel == "." else rel
        if pular and (rel == pular or rel.startswith(pular + os.sep)):
            dirs[:] = []
            continue
        alvo = os.path.join(dst, rel) if rel else dst
        if os.path.lexists(alvo) and (os.path.islink(alvo) or not os.path.isdir(alvo)) and rel:
            os.remove(alvo)
        os.makedirs(alvo, exist_ok=True)
        ligacoes = [d for d in dirs if os.path.islink(os.path.join(root, d))]
        for nome in files + ligacoes:
            _copiar_por_cima(os.path.join(root, nome), os.path.join(alvo, nome))


def _tamanho_pasta(caminho):
    total = 0
    for root, _dirs, files in os.walk(caminho, followlinks=False):
        for fn in files:
            fp = os.path.join(root, fn)
            try:
                total += os.lstat(fp).st_size
            except OSError:
                continue
    return total


def _escrever_json_atomico(path, data):
    parent = os.path.dirname(path)
    os.makedirs(parent, mode=0o700, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".win11-", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, path)
    except Exception:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise


def _podar_antigos(preservar=None):
    preservar_set = set(preservar or ())
    pontos = listar()
    if len(pontos) <= MAX_PONTOS:
        return
    # pontos está do mais novo para o mais antigo
    excesso = len(pontos) - MAX_PONTOS
    for p in reversed(pontos):
        if excesso <= 0:
            break
        if p["id"] in preservar_set:
            continue
        pdir = p["path"]
        if _ler_marcador(pdir) is None:
            continue
        try:
            shutil.rmtree(pdir)
            excesso -= 1
        except OSError:
            continue


def listar():
    """Retorna lista de pontos válidos (mais recente primeiro)."""
    if not os.path.isdir(PONTOS_ROOT):
        return []
    pontos = []
    for nome in os.listdir(PONTOS_ROOT):
        if not _ID_RE.match(nome):
            continue
        pdir = os.path.join(PONTOS_ROOT, nome)
        if not os.path.isdir(pdir) or os.path.islink(pdir):
            continue
        meta = _ler_marcador(pdir)
        if meta is None:
            continue
        criado_em = meta.get("criado_em", "")
        data_fmt = criado_em
        try:
            dt = datetime.datetime.fromisoformat(criado_em)
            data_fmt = dt.strftime("%d/%m/%Y às %H:%M")
        except ValueError:
            pass
        pontos.append({
            "id": nome,
            "descricao": str(meta.get("descricao") or "Ponto sem nome"),
            "criado_em": criado_em,
            "data_fmt": data_fmt,
            "automatico": bool(meta.get("automatico", False)),
            "path": pdir,
            "tamanho_bytes": _tamanho_pasta(pdir),
        })
    pontos.sort(key=lambda x: x["id"], reverse=True)
    return pontos


def _esperar_xfconfd(limite=7.0):
    pasta = os.path.join(HOME, XFCONF_REL)
    if os.path.isdir(pasta) and shutil.which("xfconf-query"):
        time.sleep(limite)


def criar(descricao="", automatico=False, preservar=None):
    """Cria um novo ponto de restauração de configurações (sem sudo)."""
    ok_espaco, livre = _espaco_livre_ok()
    if not ok_espaco:
        mb = livre // (1024 * 1024)
        raise RuntimeError(
            f"Espaço livre insuficiente ({mb} MB). São necessários pelo menos 500 MB livres."
        )

    # O xfconfd grava o XML com alguns segundos de atraso: sem esta espera, a
    # ultima mudanca feita pela pessoa ficaria fora do ponto.
    _esperar_xfconfd()

    desc = (descricao or "").strip() or ("Antes de restaurar" if automatico else "Ponto manual")
    ponto_id = _gerar_id()
    pdir = os.path.join(PONTOS_ROOT, ponto_id)
    files_dir = os.path.join(pdir, "files")
    os.makedirs(files_dir, mode=0o700, exist_ok=True)
    os.chmod(pdir, 0o700)

    existentes = []
    ausentes = []
    try:
        for rel in CONFIG_RELS:
            src = os.path.join(HOME, rel)
            if os.path.lexists(src):
                dst = os.path.join(files_dir, rel)
                _copiar_item(src, dst)
                existentes.append(rel)
            else:
                ausentes.append(rel)

        dpkg_lista = _coletar_pacotes_dpkg()
        with open(os.path.join(pdir, DPKG_FILE), "w", encoding="utf-8") as fh:
            if dpkg_lista:
                fh.write("\n".join(dpkg_lista) + "\n")
        os.chmod(os.path.join(pdir, DPKG_FILE), 0o600)

        flatpak_lista = _coletar_flatpaks()
        with open(os.path.join(pdir, FLATPAK_FILE), "w", encoding="utf-8") as fh:
            if flatpak_lista:
                fh.write("\n".join(flatpak_lista) + "\n")
        os.chmod(os.path.join(pdir, FLATPAK_FILE), 0o600)

        _escrever_json_atomico(
            os.path.join(pdir, ESTADO_NAME),
            {"existentes": existentes, "ausentes": ausentes},
        )
        criado_em = datetime.datetime.now().isoformat(timespec="seconds")
        _escrever_json_atomico(
            os.path.join(pdir, MARKER_NAME),
            {
                "criado_por": CRIADO_POR,
                "versao": 1,
                "id": ponto_id,
                "descricao": desc,
                "criado_em": criado_em,
                "automatico": bool(automatico),
            },
        )
    except Exception:
        shutil.rmtree(pdir, ignore_errors=True)
        raise

    preservar_set = {ponto_id}
    if preservar:
        preservar_set.update(preservar)
    _podar_antigos(preservar=preservar_set)

    return {
        "id": ponto_id,
        "descricao": desc,
        "criado_em": criado_em,
        "automatico": bool(automatico),
        "path": pdir,
    }


def _ler_nomes_lista(caminho):
    nomes = set()
    if not os.path.isfile(caminho):
        return nomes
    try:
        with open(caminho, "r", encoding="utf-8", errors="ignore") as fh:
            for ln in fh:
                s = ln.strip()
                if not s:
                    continue
                nome = s.split("\t", 1)[0].strip()
                if nome:
                    nomes.add(nome)
    except OSError:
        pass
    return nomes


def diferencas_programas(ponto_id):
    """Compara programas instalados agora com os registrados no ponto."""
    pdir = _caminho_ponto(ponto_id)
    if _ler_marcador(pdir) is None:
        raise FileNotFoundError(f"Ponto '{ponto_id}' não encontrado.")

    dpkg_antes = _ler_nomes_lista(os.path.join(pdir, DPKG_FILE))
    dpkg_agora = {ln.split("\t", 1)[0].strip() for ln in _coletar_pacotes_dpkg() if ln.strip()}

    fp_antes = _ler_nomes_lista(os.path.join(pdir, FLATPAK_FILE))
    fp_agora = {ln.split("\t", 1)[0].strip() for ln in _coletar_flatpaks() if ln.strip()}

    return {
        "apt_instalados": sorted(dpkg_agora - dpkg_antes),
        "apt_removidos": sorted(dpkg_antes - dpkg_agora),
        "flatpak_instalados": sorted(fp_agora - fp_antes),
        "flatpak_removidos": sorted(fp_antes - fp_agora),
    }


def _coletar_props_xml(node, prefix=""):
    items = []
    for child in node:
        if child.tag != "property":
            continue
        name = child.attrib.get("name", "")
        path = f"{prefix}/{name}" if prefix else f"/{name}"
        ptype = child.attrib.get("type", "")
        if ptype == "empty":
            items.extend(_coletar_props_xml(child, path))
        else:
            items.append((path, child))
            items.extend(_coletar_props_xml(child, path))
    return items


def _xfconf_exec(args):
    subprocess.run(
        ["xfconf-query", *args],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        shell=False,
    )


def _assinatura(node):
    if node.attrib.get("type") == "array":
        return ("array", tuple((v.attrib.get("type"), v.attrib.get("value")) for v in node if v.tag == "value"))
    return (node.attrib.get("type"), node.attrib.get("value"))


def _ler_canal(pasta, canal):
    try:
        return dict(_coletar_props_xml(ET.parse(os.path.join(pasta, f"{canal}.xml")).getroot()))
    except (OSError, ET.ParseError):
        return None


def _restaurar_xfconf(xfconf_src, xfconf_atual=None):
    """Aplica as propriedades do ponto. Com xfconf_atual (copia recem-feita do estado
    de agora) mexe so no que difere: regravar tudo de uma vez derruba o xfsettingsd."""
    if not shutil.which("xfconf-query") or not os.path.isdir(xfconf_src):
        return
    for channel in XFCONF_CHANNELS:
        alvo = _ler_canal(xfconf_src, channel)
        if alvo is None:
            continue
        atual = _ler_canal(xfconf_atual, channel) if xfconf_atual else None

        rc, out, _ = _run_cmd(["xfconf-query", "-c", channel, "-l"], timeout=10)
        if rc == 0:
            for prop in out.splitlines():
                prop = prop.strip()
                if prop.startswith("/") and prop not in alvo:
                    _xfconf_exec(["-c", channel, "-p", prop, "-r"])

        for prop, node in alvo.items():
            antes = atual.get(prop) if atual else None
            if antes is not None and _assinatura(antes) == _assinatura(node):
                continue
            ptype = node.attrib.get("type", "")
            if not ptype:
                continue
            # So apaga antes de gravar se o tipo mudou
            if atual is None or (antes is not None and antes.attrib.get("type") != ptype):
                _xfconf_exec(["-c", channel, "-p", prop, "-r"])
            if ptype == "array":
                values = [c for c in node if c.tag == "value"]
                if not values:
                    _xfconf_exec(["-c", channel, "-p", prop, "-r"])
                    continue
                cmd = ["-c", channel, "-p", prop, "-n", "-a"]
                for v in values:
                    cmd.extend(["-t", v.attrib.get("type", "string"), "-s", v.attrib.get("value", "")])
                _xfconf_exec(cmd)
            else:
                _xfconf_exec(["-c", channel, "-p", prop, "-n", "-t", ptype, "-s", node.attrib.get("value", "")])


def _rodando(nome):
    return _run_cmd(["pgrep", "-u", str(os.getuid()), "-x", nome], timeout=4)[0] == 0


def _iniciar(nome):
    try:
        subprocess.Popen([nome], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        pass


def _fechar_painel():
    if not shutil.which("xfce4-panel"):
        return False
    _run_cmd(["xfce4-panel", "-q"], timeout=8)
    for _ in range(20):
        rc, _, _ = _run_cmd(["pgrep", "-x", "xfce4-panel"], timeout=4)
        if rc != 0:
            break
        time.sleep(0.2)
    return True


def _reabrir_painel():
    if not shutil.which("xfce4-panel"):
        return
    try:
        subprocess.Popen(
            ["xfce4-panel"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            shell=False,
        )
    except OSError:
        pass


def _remover_caminho(alvo):
    if os.path.isdir(alvo) and not os.path.islink(alvo):
        shutil.rmtree(alvo)
    elif os.path.lexists(alvo):
        os.remove(alvo)


def _aplicar_arquivos_ponto(pdir, atual_dir=None):
    files_dir = os.path.join(pdir, "files")
    estado_path = os.path.join(pdir, ESTADO_NAME)
    estado = {"existentes": [], "ausentes": []}
    if os.path.isfile(estado_path):
        with open(estado_path, "r", encoding="utf-8") as fh:
            estado = json.load(fh)

    permitidos = set(CONFIG_RELS)
    for rel in estado.get("existentes", []):
        if rel not in permitidos:
            continue
        src = os.path.join(files_dir, rel)
        dst = os.path.join(HOME, rel)
        if not os.path.lexists(src):
            continue
        if rel == ".config/xfce4":
            # Copia tudo exceto xfconf XML (restaurado via xfconf-query)
            _mesclar(src, dst, pular="xfconf/xfce-perchannel-xml")
        elif rel == ".local/share/applications" and os.path.isdir(src) and not os.path.islink(src) and not os.path.islink(dst):
            # Mescla: atalhos de programas instalados depois do ponto continuam
            # no menu (os programas nao sao removidos pela restauracao).
            _mesclar(src, dst)
        else:
            if os.path.lexists(dst):
                _remover_caminho(dst)
            _copiar_item(src, dst)

    for rel in estado.get("ausentes", []):
        if rel not in permitidos or rel == ".local/share/applications":
            continue
        alvo = os.path.join(HOME, rel)
        if os.path.lexists(alvo):
            _remover_caminho(alvo)

    xfconf_src = os.path.join(files_dir, XFCONF_REL)
    atual = os.path.join(atual_dir, "files", XFCONF_REL) if atual_dir else None
    _restaurar_xfconf(xfconf_src, atual)


def restaurar(ponto_id):
    """Restaura um ponto. Cria ponto automático antes e reverte se houver falha."""
    pdir = _caminho_ponto(ponto_id)
    if _ler_marcador(pdir) is None:
        raise FileNotFoundError(f"Ponto '{ponto_id}' não encontrado.")

    diffs = diferencas_programas(ponto_id)
    backup = criar(descricao="Antes de restaurar", automatico=True, preservar={ponto_id})
    backup_dir = backup["path"]

    ajustes_rodando = _rodando("xfsettingsd")
    painel_fechado = _fechar_painel()
    try:
        _aplicar_arquivos_ponto(pdir, backup_dir)
    except Exception as exc:
        # Tenta voltar ao ponto automático salvo antes de restaurar
        try:
            _aplicar_arquivos_ponto(backup_dir)
        except Exception as exc_rev:
            raise RuntimeError(
                f"Falha ao restaurar ({exc}) e também ao reverter ({exc_rev}). "
                f"Ponto automático preservado em: {backup['id']}"
            ) from exc
        raise RuntimeError(
            f"Falha ao restaurar ({exc}). As configurações foram revertidas para '{backup['id']}'."
        ) from exc
    finally:
        if shutil.which("update-desktop-database"):
            apps_dir = os.path.join(HOME, ".local", "share", "applications")
            if os.path.isdir(apps_dir):
                _run_cmd(["update-desktop-database", apps_dir], timeout=10)
        if ajustes_rodando:
            # tema, atalhos e teclado dependem dele: religa se tiver caido
            time.sleep(1)
            if not _rodando("xfsettingsd"):
                _iniciar("xfsettingsd")
        if painel_fechado:
            _reabrir_painel()

    return {
        "ok": True,
        "backup_id": backup["id"],
        "diferencas": diffs,
    }


def apagar(ponto_id):
    """Apaga um ponto criado por este programa (verifica arquivo marcador)."""
    pdir = _caminho_ponto(ponto_id)
    if not os.path.isdir(pdir):
        raise FileNotFoundError(f"Ponto '{ponto_id}' não encontrado.")
    if _ler_marcador(pdir) is None:
        raise PermissionError("Esta pasta não possui marcador válido e não será apagada.")
    shutil.rmtree(pdir)
    return True


def _formatar_diferencas(diffs):
    linhas = []
    if diffs["apt_instalados"]:
        linhas.append(f"Pacotes instalados desde o ponto ({len(diffs['apt_instalados'])}): " + ", ".join(diffs["apt_instalados"][:15]))
    if diffs["apt_removidos"]:
        linhas.append(f"Pacotes removidos desde o ponto ({len(diffs['apt_removidos'])}): " + ", ".join(diffs["apt_removidos"][:15]))
    if diffs["flatpak_instalados"]:
        linhas.append(f"Flatpaks instalados desde o ponto ({len(diffs['flatpak_instalados'])}): " + ", ".join(diffs["flatpak_instalados"][:10]))
    if diffs["flatpak_removidos"]:
        linhas.append(f"Flatpaks removidos desde o ponto ({len(diffs['flatpak_removidos'])}): " + ", ".join(diffs["flatpak_removidos"][:10]))
    if not linhas:
        return "Nenhuma diferença de programas detectada."
    return "\n".join(linhas)


def _travar():
    """Uma operacao por vez: duas restauracoes juntas corromperiam as configuracoes."""
    _garantir_raiz()
    fh = open(os.path.join(PONTOS_ROOT, ".trava"), "w", encoding="utf-8")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        raise RuntimeError("Já existe uma operação de ponto de restauração em andamento.") from None
    os.set_inheritable(fh.fileno(), False)
    return fh


def main():
    parser = argparse.ArgumentParser(description="Gerenciador de pontos de restauração de configurações.")
    sub = parser.add_subparsers(dest="acao", required=True)

    p_criar = sub.add_parser("criar", help="Cria um novo ponto de restauração.")
    p_criar.add_argument("--descricao", "-d", default="", help="Descrição do ponto.")

    p_listar = sub.add_parser("listar", help="Lista os pontos salvos.")
    p_listar.add_argument("--json", action="store_true", help="Exibe em JSON.")

    p_rest = sub.add_parser("restaurar", help="Restaura um ponto salvo.")
    p_rest.add_argument("id", help="Identificador do ponto (AAAA-MM-DD_HH-MM-SS).")
    p_rest.add_argument("--sim", action="store_true", help="Não pede confirmação.")

    p_del = sub.add_parser("apagar", help="Apaga um ponto salvo.")
    p_del.add_argument("id", help="Identificador do ponto.")
    p_del.add_argument("--sim", action="store_true", help="Não pede confirmação.")

    args = parser.parse_args()
    try:
        trava = _travar() if args.acao != "listar" else None  # noqa: F841 (solta ao sair)
        if args.acao == "criar":
            desc = args.descricao
            if not desc and sys.stdin.isatty():
                desc = input("Descrição do ponto: ").strip()
            p = criar(descricao=desc)
            print(f"Ponto criado: {p['id']} ({p['descricao']})")
            return 0

        if args.acao == "listar":
            pontos = listar()
            if args.json:
                print(json.dumps(pontos, ensure_ascii=False, indent=2))
            elif not pontos:
                print("Nenhum ponto de restauração encontrado.")
            else:
                for p in pontos:
                    mb = p["tamanho_bytes"] / (1024 * 1024)
                    print(f"{p['id']}  {p['data_fmt']}  ({mb:.1f} MB)  {p['descricao']}")
            return 0

        if args.acao == "restaurar":
            diffs = diferencas_programas(args.id)
            print("Atenção: seus arquivos pessoais não serão afetados.")
            print("Programas não são instalados nem removidos automaticamente.")
            print(_formatar_diferencas(diffs))
            if not args.sim:
                resp = input("Confirmar restauração? [s/N]: ").strip().lower()
                if resp not in ("s", "sim"):
                    print("Cancelado.")
                    return 0
            res = restaurar(args.id)
            print(f"Restauração concluída. Ponto automático anterior: {res['backup_id']}")
            return 0

        if args.acao == "apagar":
            if not args.sim:
                resp = input(f"Apagar o ponto {args.id}? [s/N]: ").strip().lower()
                if resp not in ("s", "sim"):
                    print("Cancelado.")
                    return 0
            apagar(args.id)
            print(f"Ponto apagado: {args.id}")
            return 0
    except Exception as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
