#!/usr/bin/env python3
"""
Biblioteca para listar e desinstalar programas do Windows instalados no
prefixo do Wine (~/.local/share/win11-programas/prefixo) SEM iniciar o Wine
ao listar.

Le as chaves Uninstall em:
  - system.reg (HKLM\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall)
  - system.reg (HKLM\\Software\\Wow6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall)
  - user.reg   (HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall)
"""
import hashlib
import os
import re
import shlex
import subprocess
import time

PREFIXO = os.path.expanduser("~/.local/share/win11-programas/prefixo")

_UNINSTALL_SECTIONS = (
    "software\\microsoft\\windows\\currentversion\\uninstall\\",
    "software\\wow6432node\\microsoft\\windows\\currentversion\\uninstall\\",
)

_KV_RE = re.compile(r'^"((?:[^"\\]|\\.)+)"=(.*)$')
_SECTION_RE = re.compile(r'^\[(.+)\](?:\s+\d+)?$')
_HEX_RE = re.compile(r'^[0-9a-fA-F]{1,4}')


def _unescape_reg(value):
    """Decodifica strings escapadas do formato .reg do Wine (inclui \\xN..\\xNNNN)."""
    out = []
    i = 0
    n = len(value)
    while i < n:
        ch = value[i]
        if ch == "\\" and i + 1 < n:
            nxt = value[i + 1]
            if nxt in ('"', "\\"):
                out.append(nxt)
                i += 2
                continue
            if nxt == "n":
                out.append("\n")
                i += 2
                continue
            if nxt == "r":
                out.append("\r")
                i += 2
                continue
            if nxt == "t":
                out.append("\t")
                i += 2
                continue
            if nxt == "x":
                mh = _HEX_RE.match(value[i + 2 : i + 6])
                if mh:
                    hex_digits = mh.group(0)
                    try:
                        out.append(chr(int(hex_digits, 16)))
                        i += 2 + len(hex_digits)
                        continue
                    except ValueError:
                        pass
        out.append(ch)
        i += 1
    return "".join(out)


def _expand_win_env(val):
    """Expande variaveis de ambiente Windows comuns em valores REG_EXPAND_SZ."""
    if not isinstance(val, str) or "%" not in val:
        return val
    user = os.environ.get("USER") or "user"
    mapping = {
        "programfiles": "C:\\Program Files",
        "programfiles(x86)": "C:\\Program Files (x86)",
        "programw6432": "C:\\Program Files",
        "systemroot": "C:\\windows",
        "windir": "C:\\windows",
        "appdata": f"C:\\users\\{user}\\AppData\\Roaming",
        "localappdata": f"C:\\users\\{user}\\AppData\\Local",
    }

    def _repl(m):
        return mapping.get(m.group(1).lower(), m.group(0))

    return re.sub(r"%([^%]+)%", _repl, val)


def _decode_hex_utf16le(hex_part):
    cleaned = re.sub(r"[\s\\]+", "", hex_part)
    parts = [p for p in cleaned.split(",") if p]
    try:
        raw_bytes = bytes(int(p, 16) for p in parts)
        return raw_bytes.decode("utf-16le", errors="ignore").rstrip("\x00")
    except ValueError:
        return ""


def _parse_reg_value(raw):
    raw = raw.strip()
    if raw.startswith('"') and raw.endswith('"') and len(raw) >= 2:
        return _unescape_reg(raw[1:-1])
    if raw.startswith("dword:"):
        try:
            return int(raw[6:], 16)
        except ValueError:
            return 0
    if raw.startswith("str(2):"):
        inner = raw[7:].strip()
        if inner.startswith('"') and inner.endswith('"'):
            return _expand_win_env(_unescape_reg(inner[1:-1]))
        return _expand_win_env(inner)
    if raw.startswith("hex(2):"):
        return _expand_win_env(_decode_hex_utf16le(raw[7:]))
    return raw


def _parse_uninstall_file(reg_path, hive_tag):
    if not os.path.isfile(reg_path):
        return {}
    entries = {}
    current_key = None
    current_data = None
    try:
        with open(reg_path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                s = line.strip()
                if not s:
                    continue
                msec = _SECTION_RE.match(s)
                if msec:
                    if current_key and current_data:
                        entries[current_key] = current_data
                    sec_name = _unescape_reg(msec.group(1))
                    norm = sec_name.lower()
                    matched = any(norm.startswith(pfx) for pfx in _UNINSTALL_SECTIONS)
                    if matched:
                        sub = norm.split("\\uninstall\\", 1)[-1]
                        if sub and "\\" not in sub:
                            current_key = f"{hive_tag}:{norm}"
                            current_data = {"_key": sec_name}
                            continue
                    current_key = None
                    current_data = None
                    continue

                if current_key is None or s.startswith("#") or s.startswith(";"):
                    continue
                mkv = _KV_RE.match(s)
                if mkv:
                    k = _unescape_reg(mkv.group(1))
                    v_raw = mkv.group(2)
                    # Suportar continuacao de linha em hex(2):
                    while v_raw.rstrip().endswith("\\"):
                        nxt_line = f.readline()
                        if not nxt_line:
                            break
                        v_raw = v_raw.rstrip()[:-1] + nxt_line.strip()
                    v = _parse_reg_value(v_raw)
                    current_data[k] = v
        if current_key and current_data:
            entries[current_key] = current_data
    except OSError:
        return {}
    return entries


def _win_to_linux_path(win_path, prefix=PREFIXO):
    """Converte caminho C:\\... do prefixo para caminho Linux (sem iniciar Wine)."""
    if not win_path:
        return ""
    p = str(win_path).strip().strip('"')
    # Remover indice de icone ",0" ao final
    if "," in p:
        base, maybe_idx = p.rsplit(",", 1)
        if maybe_idx.strip().lstrip("-").isdigit():
            p = base.strip().strip('"')
    if len(p) >= 3 and p[1] == ":" and p[2] in ("\\", "/"):
        drive = p[0].lower()
        rest = p[3:].replace("\\", "/").lstrip("/")
        drive_dir = os.path.join(prefix, "dosdevices", f"{drive}:")
        if not os.path.exists(drive_dir) and drive == "c":
            drive_dir = os.path.join(prefix, "drive_c")
        candidate = os.path.join(drive_dir, rest)
        if os.path.isfile(candidate):
            return candidate
        # Busca case-insensitive leve nos diretorios
        cur = drive_dir
        for part in rest.split("/"):
            if not part or not os.path.isdir(cur):
                return ""
            nxt = os.path.join(cur, part)
            if os.path.exists(nxt):
                cur = nxt
            else:
                low = part.lower()
                found = None
                try:
                    for item in os.listdir(cur):
                        if item.lower() == low:
                            found = os.path.join(cur, item)
                            break
                except OSError:
                    return ""
                if not found:
                    return ""
                cur = found
        return cur if os.path.isfile(cur) else ""
    return ""


def _find_icon(data, prefix=PREFIXO):
    disp_icon = data.get("DisplayIcon", "")
    if isinstance(disp_icon, str) and disp_icon:
        path = _win_to_linux_path(disp_icon, prefix)
        if path and path.lower().endswith((".png", ".svg", ".xpm", ".ico")):
            return path
    return "application-x-ms-dos-executable"


def _format_size(kb_val):
    if not isinstance(kb_val, int) or kb_val <= 0:
        return ""
    if kb_val >= 1024 * 1024:
        return f"{kb_val / (1024 * 1024):.1f} GB".replace(".", ",")
    if kb_val >= 1024:
        return f"{kb_val / 1024:.1f} MB".replace(".", ",")
    return f"{kb_val} KB"


def _make_id(raw_key):
    return "win:" + hashlib.sha1(raw_key.encode("utf-8", errors="ignore")).hexdigest()[:16]


def listar(prefix=None):
    """
    Lista programas do Windows instalados sem iniciar o Wine.
    Retorna lista de dicts:
      {id, nome, editor, versao, tamanho, icone, desinstalar}
    """
    pfx = prefix or PREFIXO
    if not os.path.isdir(pfx):
        return []

    raw_entries = {}
    raw_entries.update(_parse_uninstall_file(os.path.join(pfx, "system.reg"), "HKLM"))
    raw_entries.update(_parse_uninstall_file(os.path.join(pfx, "user.reg"), "HKCU"))

    items = []
    seen = set()
    for reg_id, data in raw_entries.items():
        if data.get("SystemComponent") == 1:
            continue
        if data.get("ReleaseType") in ("Update", "Hotfix", "Security Update"):
            continue
        if data.get("ParentKeyName"):
            continue
        nome = str(data.get("DisplayName", "") or "").strip()
        desinstalar_cmd = str(
            data.get("QuietUninstallString") or data.get("UninstallString") or ""
        ).strip()
        if not nome or not desinstalar_cmd:
            continue
        editor = str(data.get("Publisher", "") or "").strip()
        versao = str(data.get("DisplayVersion", "") or "").strip()
        dedup = (nome.lower(), versao.lower())
        if dedup in seen:
            continue
        seen.add(dedup)

        items.append({
            "id": _make_id(reg_id),
            "nome": nome,
            "editor": editor,
            "versao": versao,
            "tamanho": _format_size(data.get("EstimatedSize", 0)),
            "icone": _find_icon(data, pfx),
            "desinstalar": str(data.get("UninstallString") or desinstalar_cmd).strip(),
        })

    items.sort(key=lambda x: x["nome"].lower())
    return items


def _split_windows_cmd(cmd_str, prefix=PREFIXO):
    """
    Separa UninstallString em lista de argumentos sem usar shell.
    Suporta caminhos entre aspas, flags /I, /X, e caminhos SEM aspas com espacos
    (procurando prefixos progressivos terminando em .exe que existam no prefixo).
    """
    cmd_str = _expand_win_env((cmd_str or "").strip())
    if not cmd_str:
        return []
    # Se nao comeca com aspas, tentar achar o .exe existente (para espacos sem aspas)
    if not cmd_str.startswith('"'):
        tokens = cmd_str.split()
        for i in range(1, len(tokens) + 1):
            cand = " ".join(tokens[:i])
            if cand.lower().endswith(".exe") and _win_to_linux_path(cand, prefix):
                rest_str = cmd_str[len(cand):].strip()
                if not rest_str:
                    return [cand]
                try:
                    rest = shlex.split(rest_str, posix=False)
                except ValueError:
                    rest = rest_str.split()
                rest = [p[1:-1] if len(p) >= 2 and p[0] == p[-1] == '"' else p for p in rest]
                return [cand] + rest
    try:
        parts = shlex.split(cmd_str, posix=False)
    except ValueError:
        parts = cmd_str.split()
    cleaned = []
    for p in parts:
        if len(p) >= 2 and p[0] == '"' and p[-1] == '"':
            cleaned.append(p[1:-1])
        else:
            cleaned.append(p)
    return cleaned


def _convert_msi_install_to_uninstall(args):
    """Converte /I ou /I{GUID} para /X ou /X{GUID} em comandos MsiExec."""
    out = []
    for a in args:
        low = a.lower()
        if low == "/i":
            out.append("/X")
        elif low.startswith("/i{"):
            out.append("/X" + a[2:])
        else:
            out.append(a)
    return out


def _processos():
    """(nome curto, argv[0] em minusculas) dos processos visiveis."""
    for d in os.listdir("/proc"):
        if d.isdigit():
            try:
                with open(f"/proc/{d}/comm", encoding="utf-8", errors="ignore") as f:
                    comm = f.read().strip()
                with open(f"/proc/{d}/cmdline", "rb") as f:
                    yield comm, f.read().split(b"\0")[0].decode("utf-8", "ignore").lower()
            except OSError:
                continue


def _wine_aberto():
    return any(comm.startswith("wineserver") for comm, _ in _processos())


def _desinstalador_vivo():
    """Desinstaladores (NSIS, Inno, 7-Zip...) continuam numa copia em ...\\Temp\\."""
    return any("\\temp\\" in arg0 for _, arg0 in _processos())


def _esperar_desinstalador(prog_id, pfx, env, havia_outros):
    """
    Espera a copia do desinstalador fechar e o Wine gravar o registro em disco
    (na saida do wineserver, ou a cada ~30 s se houver outro programa aberto).
    """
    try:
        espera = subprocess.Popen(["wineserver", "-w"], env=env, shell=False)
    except OSError:
        return
    limite = time.monotonic() + 45
    try:
        while espera.poll() is None:
            if not any(i["id"] == prog_id for i in listar(pfx)):
                return
            # Sem outro programa aberto antes, basta esperar o Wine fechar: a pessoa
            # pode demorar quanto quiser na janela do desinstalador.
            if not havia_outros or _desinstalador_vivo():
                limite = time.monotonic() + 45
            elif time.monotonic() > limite:
                return
            time.sleep(1)
    finally:
        if espera.poll() is None:
            espera.terminate()
            espera.wait()


def desinstalar(prog_id, prefix=None):
    """
    Executa o desinstalador registrado para `prog_id` dentro do prefixo Wine.
    Retorna (codigo_retorno, mensagem).
    """
    pfx = prefix or PREFIXO
    alvo = None
    for item in listar(pfx):
        if item["id"] == prog_id:
            alvo = item
            break
    if alvo is None:
        return 1, "Programa do Windows não encontrado no registro."

    cmd_str = alvo["desinstalar"]
    args = _split_windows_cmd(cmd_str, pfx)
    if not args:
        return 1, "Comando de desinstalação vazio."

    env = dict(os.environ)
    env["WINEPREFIX"] = pfx
    env["WINEARCH"] = "win64"

    # Tratamento especial para MsiExec /I -> /X ou chamada direta com wine msiexec
    exe_low = os.path.basename(args[0].replace("\\", "/")).lower()
    if exe_low in ("msiexec", "msiexec.exe"):
        rest = _convert_msi_install_to_uninstall(args[1:])
        # A confirmacao ja foi feita na nossa janela; sem isto o Wine mostra o
        # assistente de instalacao ("Resuming... Install") ao remover.
        if not any(x.lower().startswith(("/q", "/passive")) for x in rest):
            rest.append("/qb")
        cmd = ["wine", "msiexec"] + rest
    else:
        linux_exe = _win_to_linux_path(args[0], pfx)
        if linux_exe:
            cmd = ["wine", linux_exe] + args[1:]
        else:
            cmd = ["wine"] + args

    try:
        env.setdefault("WINEDEBUG", "-all")
        havia_outros = _wine_aberto()
        proc = subprocess.run(cmd, env=env, shell=False)
        _esperar_desinstalador(prog_id, pfx, env, havia_outros)
        # Limpar atalhos obsoletos apos desinstalar
        try:
            import atalhos
            atalhos.ajustar_atalhos(limpar_quebrados=True)
        except Exception:
            pass
        # Conferir se a chave realmente sumiu do registro antes de dizer "desinstalado"
        ainda_existe = any(item["id"] == prog_id for item in listar(pfx))
        if not ainda_existe:
            return 0, f"'{alvo['nome']}' desinstalado."
        if proc.returncode == 0:
            return 1, f"O desinstalador terminou, mas '{alvo['nome']}' ainda aparece como instalado."
        return proc.returncode, f"O desinstalador terminou com código {proc.returncode}."
    except FileNotFoundError:
        return 127, "Wine não encontrado. Rode: sudo bash ~/.local/share/win11-programas/app/preparar-programas.sh"
    except Exception as e:
        return 1, str(e)


if __name__ == "__main__":
    import json
    print(json.dumps(listar(), ensure_ascii=False, indent=2))
