#!/usr/bin/env python3
"""
Ajusta os arquivos .desktop criados pelo Wine apos a instalacao de programas:
- Extrai icone na maior resolucao possivel (wrestool/icotool, se disponiveis)
- Limpa o nome (remove extensoes e sufixos ruidosos)
- Remove atalhos de "Uninstall" / "Desinstalar" / "Readme" / "Leia-me" do menu
- Define StartupWMClass para a barra de tarefas mostrar o icone certo
- Evita duplicados na Area de Trabalho
- Marca como confiavel (metadata::xfce-exe-checksum) SOMENTE os .desktop criados
  pelo proprio Wine / por este script (registrados em um arquivo de controle).

Nunca usa shell=True.
"""
import configparser
import glob
import hashlib
import os
import re
import shlex
import shutil
import subprocess
import tempfile

BASE_DIR = os.path.expanduser("~/.local/share/win11-programas")
PREFIXO = os.path.join(BASE_DIR, "prefixo")
ICON_DIR = os.path.join(BASE_DIR, "icones")
REGISTRY_FILE = os.path.join(BASE_DIR, "atalhos-gerenciados.txt")
APPS_DIR = os.path.expanduser("~/.local/share/applications/wine")
DESKTOP_DIR = os.path.expanduser("~/Área de Trabalho")
DESKTOP_DIR_EN = os.path.expanduser("~/Desktop")

_NOISE_ALWAYS_RE = re.compile(
    r"\b(uninstall|desinstalar|desinstalador|readme|leia-me|leiame)\b",
    re.IGNORECASE,
)
_NOISE_NON_EXE_MENU_RE = re.compile(
    r"\b(manual|help|ajuda|visit web|website)\b",
    re.IGNORECASE,
)
_ICO_PNG_RES_RE = re.compile(r"_(\d+)x(\d+)x(\d+)\.png$", re.IGNORECASE)
_WINE_CMDS = {
    d + n for d in ("", "/usr/bin/") for n in ("wine", "wine-stable", "wine64", "wine64-stable")
}
_WINEPREFIX_RE = re.compile(r'WINEPREFIX=(?:"([^"]+)"|\'([^\']+)\'|(\S+))')


def _load_managed():
    if not os.path.isfile(REGISTRY_FILE):
        return set()
    try:
        with open(REGISTRY_FILE, "r", encoding="utf-8", errors="ignore") as f:
            return {ln.strip() for ln in f if ln.strip()}
    except OSError:
        return set()


def _save_managed(paths):
    os.makedirs(os.path.dirname(REGISTRY_FILE), exist_ok=True)
    with open(REGISTRY_FILE, "w", encoding="utf-8") as f:
        for p in sorted(paths):
            f.write(p + "\n")


def _get_desktop_dirs():
    dirs = []
    seen_real = set()
    candidates = []
    # Priorizar xdg-user-dir se disponivel
    if shutil.which("xdg-user-dir"):
        try:
            r = subprocess.run(
                ["xdg-user-dir", "DESKTOP"],
                capture_output=True, text=True, timeout=3, shell=False,
            )
            p = r.stdout.strip()
            if p:
                candidates.append(p)
        except Exception:
            pass
    candidates.extend([DESKTOP_DIR, DESKTOP_DIR_EN])
    for d in candidates:
        if not os.path.isdir(d):
            continue
        real_d = os.path.realpath(d)
        if real_d not in seen_real:
            seen_real.add(real_d)
            dirs.append(d)
    return dirs


def _matches_our_prefix(exec_line):
    """Retorna True SOMENTE se Exec= contiver WINEPREFIX= apontando exatamente para PREFIXO."""
    if not exec_line:
        return False
    m = _WINEPREFIX_RE.search(exec_line)
    if not m:
        return False
    val = m.group(1) or m.group(2) or m.group(3) or ""
    # Remover possiveis escapes de shell simples (ex.: espaco escapado)
    val = val.replace("\\ ", " ")
    return os.path.realpath(os.path.expanduser(val)) == os.path.realpath(PREFIXO)


def _split_exec_tokens(exec_line):
    """
    Divide Exec= como a especificacao manda: primeiro o escape do arquivo .desktop
    (duas barras viram uma), depois as regras do shell. O Wine escreve, por ex.:
    wine-stable C:\\\\ProgramData\\\\...\\\\Start\\ Menu\\\\Programa.lnk
    """
    sem_escape = exec_line.replace("\\\\", "\\")
    try:
        return shlex.split(sem_escape, posix=True)
    except ValueError:
        return []


def _extract_target_ref(exec_line):
    """
    Descobre o alvo real (.exe ou .lnk) mencionado na linha Exec= do Wine,
    ignorando start.exe (usado pelo Wine 9.0 com /Unix ...lnk).
    """
    if not exec_line:
        return ""
    tokens = _split_exec_tokens(exec_line)
    lnk_candidate = ""
    for tok in reversed(tokens):
        low = tok.lower()
        if low.endswith(".lnk") and not lnk_candidate:
            lnk_candidate = tok
        elif low.endswith(".exe"):
            base = os.path.basename(low.replace("\\", "/"))
            if base == "start.exe":
                continue
            return tok
    return lnk_candidate


def _extract_target_exe(exec_line):
    """Mantido por compatibilidade; retorna o alvo .exe ou .lnk."""
    return _extract_target_ref(exec_line)


def _resolve_win_exe_path(exe_ref):
    """Resolve caminho de .exe ou .lnk do prefixo quando o Exec usa formato Windows ou Unix."""
    if not exe_ref:
        return ""
    p = exe_ref.strip('"')
    # Wine costuma escapar espacos fora de aspas com "\ "
    if os.path.isfile(p):
        return p
    unesc = p.replace("\\ ", " ")
    if os.path.isfile(unesc):
        return unesc
    if len(p) >= 3 and p[1] == ":" and p[2] in ("\\", "/"):
        drive = p[0].lower()
        rest = p[3:].replace("\\", "/").lstrip("/")
        cand = os.path.join(PREFIXO, "dosdevices", f"{drive}:", rest)
        if os.path.isfile(cand):
            return cand
        cand2 = os.path.join(PREFIXO, "drive_c", rest)
        if os.path.isfile(cand2):
            return cand2
    return ""


def _lnk_abre_programa(lnk):
    """True se o .lnk aponta para um .exe (e nao para um .chm/.html de ajuda)."""
    try:
        with open(lnk, "rb") as f:
            dados = f.read(65536).lower()
    except OSError:
        return False
    return b".exe" in dados or ".exe".encode("utf-16-le") in dados


def _extract_best_icon(exe_path, app_slug):
    """
    Usa wrestool + icotool (se instalados) para extrair o maior icone PNG
    de um executavel Windows. Retorna o caminho do PNG ou ''.
    """
    if not exe_path or not os.path.isfile(exe_path):
        return ""
    if not (shutil.which("wrestool") and shutil.which("icotool")):
        return ""
    os.makedirs(ICON_DIR, exist_ok=True)
    out_png = os.path.join(ICON_DIR, f"{app_slug}.png")

    with tempfile.TemporaryDirectory(prefix="win11-ico-") as tmp:
        ico_path = os.path.join(tmp, "app.ico")
        try:
            r = subprocess.run(
                ["wrestool", "-x", "-t", "14", exe_path],
                capture_output=True, timeout=10, shell=False,
            )
            if r.returncode != 0 or not r.stdout:
                return ""
            with open(ico_path, "wb") as f:
                f.write(r.stdout)
        except Exception:
            return ""

        try:
            r2 = subprocess.run(
                ["icotool", "-x", "-o", tmp, ico_path],
                capture_output=True, timeout=10, shell=False,
            )
            if r2.returncode != 0:
                return ""
        except Exception:
            return ""

        pngs = glob.glob(os.path.join(tmp, "*.png"))
        if not pngs:
            return ""
        # Escolher pela maior resolucao (LxA) e maior profundidade (BPP) do nome gerado pelo icotool
        def _png_score(p):
            m = _ICO_PNG_RES_RE.search(os.path.basename(p))
            if m:
                w, h, bpp = int(m.group(1)), int(m.group(2)), int(m.group(3))
                return (1, w * h, bpp, os.path.getsize(p))
            return (0, 0, 0, os.path.getsize(p))
        best = max(pngs, key=_png_score)
        try:
            shutil.copy2(best, out_png)
            return out_png
        except OSError:
            return ""


def _clean_name(raw_name):
    name = (raw_name or "").strip()
    name = re.sub(r"\.(lnk|exe|desktop)$", "", name, flags=re.IGNORECASE).strip()
    name = re.sub(r"\s+", " ", name)
    return name


def _is_our_wine_desktop(sec):
    exec_line = sec.get("Exec", "")
    return _matches_our_prefix(exec_line)


def _pode_confiar(cp):
    """
    So e confiavel o atalho que o Wine escreveria: env WINEPREFIX=<o nosso> wine
    <programa ja instalado no prefixo>. Conter esse texto no meio do comando nao basta.
    """
    if cp.sections() != ["Desktop Entry"]:
        return False
    sec = cp["Desktop Entry"]
    if sec.get("Type", "") != "Application":
        return False
    tokens = _split_exec_tokens(sec.get("Exec", ""))
    if len(tokens) < 4 or tokens[0] not in ("env", "/usr/bin/env"):
        return False
    if tokens[1] != "WINEPREFIX=" + PREFIXO:
        return False
    if tokens[2] not in _WINE_CMDS:
        return False
    resto = tokens[3:]
    if resto[0].replace("\\", "/").rsplit("/", 1)[-1].lower() in ("start", "start.exe"):
        resto = resto[1:]
        if resto and resto[0].lower() == "/unix":
            resto = resto[1:]
    if not resto or not resto[0].lower().endswith((".exe", ".lnk")):
        return False
    alvo = _resolve_win_exe_path(resto[0])
    if not alvo:
        return False
    alvo = os.path.realpath(alvo)
    unidade_c = os.path.join(os.path.realpath(PREFIXO), "drive_c")
    if not alvo.startswith(unidade_c + os.sep):
        return False
    # cmd.exe, msiexec.exe etc. executariam o que vier nos argumentos
    return not alvo.lower().startswith(os.path.join(unidade_c, "windows").lower() + os.sep)


def _mark_trusted_xfce(desktop_path):
    """Marca .desktop como confiavel no XFCE via gio set metadata::xfce-exe-checksum."""
    if not shutil.which("gio"):
        return False
    try:
        with open(desktop_path, "rb") as f:
            sha = hashlib.sha256(f.read()).hexdigest()
        r = subprocess.run(
            ["gio", "set", desktop_path, "metadata::xfce-exe-checksum", sha],
            capture_output=True, timeout=5, shell=False,
        )
        return r.returncode == 0
    except Exception:
        return False


def _rewrite_desktop(path, sec_updates, drop_file=False):
    if drop_file:
        try:
            os.remove(path)
        except OSError:
            pass
        return False
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    cp.read(path, encoding="utf-8")
    if "Desktop Entry" not in cp:
        return False
    for k, v in sec_updates.items():
        if v is None:
            cp.remove_option("Desktop Entry", k)
        else:
            cp.set("Desktop Entry", k, v)
    with open(path, "w", encoding="utf-8") as f:
        cp.write(f, space_around_delimiters=False)
    return True


def _adjust_one_desktop(path, is_desktop_dir, seen_desktop_names, managed_before):
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    try:
        cp.read(path, encoding="utf-8")
    except Exception:
        return None
    if "Desktop Entry" not in cp:
        return None
    sec = cp["Desktop Entry"]
    exec_line = sec.get("Exec", "")
    # Nunca tocar em (nem apagar) .desktop cujo Exec nao contenha exatamente o nosso WINEPREFIX
    if not _is_our_wine_desktop(sec):
        return None

    raw_name = sec.get("Name", os.path.splitext(os.path.basename(path))[0])
    clean = _clean_name(raw_name)
    exe_ref = _extract_target_ref(exec_line)
    is_exe_target = exe_ref.lower().endswith(".exe") if exe_ref else False
    aponta_programa = is_exe_target or _lnk_abre_programa(_resolve_win_exe_path(exe_ref))

    # Remover atalhos ruidosos (Uninstall/Readme sempre; manual/help/website so no menu e se nao for .exe)
    if _NOISE_ALWAYS_RE.search(clean) or (
        not is_desktop_dir and not aponta_programa and _NOISE_NON_EXE_MENU_RE.search(clean)
    ):
        try:
            os.remove(path)
        except OSError:
            pass
        return None

    # Evitar duplicados na Area de Trabalho
    if is_desktop_dir:
        key = clean.lower()
        if key in seen_desktop_names:
            try:
                os.remove(path)
            except OSError:
                pass
            return None
        seen_desktop_names.add(key)

    updates = {"Name": clean}
    exe_path = _resolve_win_exe_path(exe_ref) if is_exe_target else ""
    if is_exe_target:
        wm_class = os.path.basename(exe_ref.replace("\\", "/"))
        if wm_class and wm_class.lower() != "start.exe":
            updates["StartupWMClass"] = wm_class.lower()

    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", clean.lower()).strip("-") or "programa"
    if exe_path:
        best_icon = _extract_best_icon(exe_path, slug)
        if best_icon:
            updates["Icon"] = best_icon

    # Se o .desktop estiver na pasta wine e nao tiver caminho de prefixo, preservar Exec
    _rewrite_desktop(path, updates)

    # Permissao de execucao e confianca SO para programa instalado no nosso prefixo
    abs_p = os.path.abspath(path)
    if is_desktop_dir and not os.path.islink(path) and _pode_confiar(cp):
        try:
            mode = os.stat(abs_p).st_mode
            os.chmod(abs_p, mode | 0o111)
        except OSError:
            pass
        _mark_trusted_xfce(abs_p)
    return abs_p


def ajustar_atalhos(limpar_quebrados=False):
    """Percorre atalhos do Wine no menu e na Area de Trabalho e aplica ajustes."""
    managed_before = _load_managed()
    managed_now = set()
    seen_desktop = set()

    # 1) Menu de aplicativos do Wine
    if os.path.isdir(APPS_DIR):
        for root, _dirs, files in os.walk(APPS_DIR):
            for fn in sorted(files):
                if not fn.endswith(".desktop"):
                    continue
                full = os.path.join(root, fn)
                res = _adjust_one_desktop(full, False, seen_desktop, managed_before)
                if res:
                    managed_now.add(res)

    # 2) Area de Trabalho (apenas atalhos criados pelo Wine)
    for ddir in _get_desktop_dirs():
        for fn in sorted(os.listdir(ddir)):
            if not fn.endswith(".desktop"):
                continue
            full = os.path.join(ddir, fn)
            res = _adjust_one_desktop(full, True, seen_desktop, managed_before)
            if res:
                managed_now.add(res)

    if limpar_quebrados:
        for old in list(managed_now):
            cp = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                cp.read(old, encoding="utf-8")
                if "Desktop Entry" not in cp:
                    continue
                sec = cp["Desktop Entry"]
                exec_line = sec.get("Exec", "")
                if not _matches_our_prefix(exec_line):
                    continue
                target_ref = _extract_target_ref(exec_line)
                target_path = _resolve_win_exe_path(target_ref)
                if target_ref and target_ref.lower().endswith((".exe", ".lnk")) and not target_path:
                    os.remove(old)
                    managed_now.discard(old)
            except Exception:
                continue

    _save_managed(managed_now)
    return sorted(managed_now)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Ajusta atalhos .desktop criados pelo Wine.")
    ap.add_argument("--limpar-quebrados", action="store_true")
    args = ap.parse_args()
    result = ajustar_atalhos(limpar_quebrados=args.limpar_quebrados)
    print(f"{len(result)} atalho(s) ajustado(s).")
