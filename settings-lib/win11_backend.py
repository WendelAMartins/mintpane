#!/usr/bin/env python3
"""
Backend real do sistema para o app Configurações (estilo visual Windows 11).
Coleta e aplica configurações reais de Tela, Som, Rede, Hardware, Contas,
Papel de Parede e Aplicativos Instalados sem depender de janelas externas.
"""
import os
import re
import glob
import shlex
import socket
import shutil
import platform
import subprocess
import configparser


def run_cmd(cmd, timeout=5, input_text=None):
    env = os.environ.copy()
    env["LC_ALL"] = "C"
    try:
        r = subprocess.run(
            cmd,
            input=input_text,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
        return r.returncode, r.stdout.strip(), r.stderr.strip()
    except subprocess.TimeoutExpired:
        return 1, "", "Tempo esgotado ao executar o comando"
    except Exception as e:
        return 1, "", str(e)


def _read_os_name():
    try:
        with open("/etc/os-release", "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if line.startswith("PRETTY_NAME="):
                    val = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if val:
                        return val
    except OSError:
        pass
    return "Linux Mint 22.3 XFCE"


def _read_mem_info():
    total_kb = avail_kb = 0
    try:
        with open("/proc/meminfo", "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    parts = line.split()
                    if len(parts) >= 2:
                        total_kb = int(parts[1])
                elif line.startswith("MemAvailable:"):
                    parts = line.split()
                    if len(parts) >= 2:
                        avail_kb = int(parts[1])
    except (OSError, ValueError):
        return "Desconhecido"
    if total_kb <= 0:
        return "Desconhecido"
    total_gb = total_kb / (1024.0 * 1024.0)
    used_gb = max(0.0, (total_kb - avail_kb) / (1024.0 * 1024.0))
    return f"{total_gb:.1f} GB total ({used_gb:.1f} GB em uso)"


def get_system_info():
    cpu = "Desconhecido"
    try:
        with open("/proc/cpuinfo", "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if line.startswith("model name"):
                    cpu = line.split(":", 1)[1].strip()
                    break
    except OSError:
        pass
    cores = os.cpu_count() or 1
    ram = _read_mem_info()
    try:
        disk = shutil.disk_usage("/")
        disk_total = f"{disk.total / (1024**3):.1f} GB"
        disk_free = f"{disk.free / (1024**3):.1f} GB"
        disk_str = f"{disk_total} total ({disk_free} livres)"
    except OSError:
        disk_str = "Desconhecido"

    os_name = _read_os_name()
    return {
        "hostname": socket.gethostname(),
        "user": os.environ.get("USER", "usuário"),
        "cpu": f"{cpu} ({cores} núcleos)",
        "ram": ram,
        "disk": disk_str,
        "os": os_name,
        "visual_edition": "estilo Windows 11",
        "kernel": f"Linux {platform.release()}",
    }


def get_displays():
    rc, out, _ = run_cmd(["xrandr", "--query"])
    if rc != 0:
        return []
    displays = []
    cur = None
    for line in out.splitlines():
        if " connected" in line:
            parts = line.split()
            if not parts:
                continue
            name = parts[0]
            primary = "primary" in parts
            cur = {"name": name, "primary": primary, "modes": [], "current": ""}
            displays.append(cur)
        elif cur and line.startswith("   "):
            m = re.match(r"^\s+(\d+x\d+)\s+(.*)$", line)
            if m:
                mode = m.group(1)
                if mode not in cur["modes"]:
                    cur["modes"].append(mode)
                if "*" in m.group(2):
                    cur["current"] = mode
    return displays


def set_display_mode(output_name, mode):
    if not output_name or not mode or not re.match(r"^\d+x\d+$", str(mode)):
        return 1, "", "Resolução inválida"
    return run_cmd(["xrandr", "--output", str(output_name), "--mode", str(mode)])


def get_volume():
    rc, out, _ = run_cmd(["pactl", "get-sink-volume", "@DEFAULT_SINK@"])
    vol = 50
    if rc == 0:
        m = re.search(r"(\d+)%", out)
        if m:
            vol = min(100, max(0, int(m.group(1))))
    rc2, mout, _ = run_cmd(["pactl", "get-sink-mute", "@DEFAULT_SINK@"])
    muted = False
    if rc2 == 0:
        low = mout.lower()
        muted = "yes" in low or "sim" in low
    return vol, muted


def set_volume(percent):
    pct = max(0, min(100, int(round(percent))))
    return run_cmd(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{pct}%"])


def set_mute(muted):
    return run_cmd(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "1" if muted else "0"])


def get_network_status():
    rc, out, _ = run_cmd(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "dev"])
    devices = []
    if rc == 0:
        for line in out.splitlines():
            parts = [p.replace(r"\:", ":") for p in re.split(r"(?<!\\):", line)]
            if len(parts) >= 4:
                devices.append({
                    "device": parts[0],
                    "type": parts[1],
                    "state": parts[2],
                    "connection": parts[3] or "Desconectado",
                })
    rc_w, wifi_state, _ = run_cmd(["nmcli", "radio", "wifi"])
    wifi_on = False
    if rc_w == 0:
        low = wifi_state.lower()
        wifi_on = "enabled" in low or "ativado" in low
    return wifi_on, devices


def set_wifi(enabled):
    return run_cmd(["nmcli", "radio", "wifi", "on" if enabled else "off"])


def get_device_manager_tree():
    tree = {
        "Processadores": [],
        "Adaptadores de vídeo": [],
        "Adaptadores de rede": [],
        "Controladores de som": [],
        "Dispositivos USB e periféricos": [],
        "Unidades de disco": [],
    }
    info = get_system_info()
    tree["Processadores"].append(info["cpu"])

    rc_pci, pci, _ = run_cmd(["lspci"])
    if rc_pci == 0:
        for line in pci.splitlines():
            low = line.lower()
            desc = line.split(":", 2)[-1].strip() if ":" in line else line
            if "vga" in low or "display" in low or "3d" in low:
                tree["Adaptadores de vídeo"].append(desc)
            elif "network" in low or "ethernet" in low or "wireless" in low:
                tree["Adaptadores de rede"].append(desc)
            elif "audio" in low or "sound" in low:
                tree["Controladores de som"].append(desc)

    rc_usb, usb, _ = run_cmd(["lsusb"])
    if rc_usb == 0:
        for line in usb.splitlines():
            m = re.search(r"ID\s+[0-9a-fA-F:]+\s+(.*)$", line)
            if m:
                name = m.group(1).strip()
                if "root hub" not in name.lower():
                    tree["Dispositivos USB e periféricos"].append(name)

    rc_blk, blk, _ = run_cmd(["lsblk", "-d", "-o", "NAME,SIZE,MODEL", "-n"])
    if rc_blk == 0:
        for line in blk.splitlines():
            s = line.strip()
            if s and not s.startswith("loop") and not s.startswith("zram"):
                tree["Unidades de disco"].append(s)

    return tree


def get_wallpapers():
    paths = []
    for folder in [
        os.path.expanduser("~/.local/share/backgrounds"),
        "/usr/share/xfce4/backdrops",
        "/usr/share/backgrounds",
    ]:
        if os.path.isdir(folder):
            for ext in ("*.jpg", "*.jpeg", "*.png", "*.webp"):
                paths.extend(glob.glob(os.path.join(folder, "**", ext), recursive=True))
    return sorted(set(paths))[:24]


def get_current_wallpaper():
    rc, props, _ = run_cmd(["xfconf-query", "-c", "xfce4-desktop", "-l"])
    if rc != 0:
        return ""
    for p in props.splitlines():
        if p.endswith(("last-image", "image-path")):
            prc, out, _ = run_cmd(["xfconf-query", "-c", "xfce4-desktop", "-p", p])
            if prc == 0 and out.strip():
                return out.strip()
    return ""


def set_wallpaper(img_path):
    if not img_path or not os.path.isfile(img_path):
        return False
    rc, props, _ = run_cmd(["xfconf-query", "-c", "xfce4-desktop", "-l"])
    if rc != 0:
        return False
    updated = False
    for p in props.splitlines():
        if p.endswith(("last-image", "image-path", "last-single-image")):
            prc, _, _ = run_cmd(["xfconf-query", "-c", "xfce4-desktop", "-p", p, "-s", img_path])
            if prc == 0:
                updated = True
    return updated


def get_local_users():
    users = []
    sudo_members = set()
    try:
        with open("/etc/group", "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if line.startswith(("sudo:", "admin:")):
                    parts = line.strip().split(":")
                    if len(parts) >= 4 and parts[3]:
                        sudo_members.update(parts[3].split(","))
    except OSError:
        pass
    try:
        with open("/etc/passwd", "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                parts = line.strip().split(":")
                if len(parts) < 7:
                    continue
                try:
                    uid = int(parts[2])
                except ValueError:
                    continue
                if 1000 <= uid < 60000:
                    uname = parts[0]
                    fullname = parts[4].split(",")[0] or uname
                    role = "Administrador" if uname in sudo_members else "Usuário Padrão"
                    users.append({"username": uname, "fullname": fullname, "role": role})
    except OSError:
        pass
    return users


def _desktop_exec_exists(sec, is_flatpak_or_snap):
    """Retorna False se TryExec ou o executável de Exec não existir (nunca ignora flatpak/snap)."""
    if is_flatpak_or_snap:
        return True
    try_exec = sec.get("TryExec", "").strip()
    if try_exec:
        if os.path.isabs(try_exec):
            if not (os.path.isfile(try_exec) and os.access(try_exec, os.X_OK)):
                return False
        elif not shutil.which(try_exec):
            return False
    exec_line = sec.get("Exec", "").strip()
    if exec_line:
        try:
            tokens = shlex.split(exec_line)
        except ValueError:
            tokens = exec_line.split()
        idx = 0
        if idx < len(tokens) and os.path.basename(tokens[idx]) == "env":
            idx += 1
        while idx < len(tokens) and "=" in tokens[idx] and not tokens[idx].startswith("-"):
            var_name = tokens[idx].split("=", 1)[0]
            if var_name and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", var_name):
                idx += 1
            else:
                break
        if idx < len(tokens):
            exe = tokens[idx]
            if os.path.basename(exe) in ("flatpak", "snap"):
                return True
            if os.path.isabs(exe):
                if not os.path.exists(exe):
                    return False
            elif not shutil.which(exe):
                return False
    return True


def get_installed_apps():
    apps = {}
    dirs = [
        "/usr/share/applications",
        os.path.expanduser("~/.local/share/applications"),
        "/var/lib/flatpak/exports/share/applications",
        os.path.expanduser("~/.local/share/flatpak/exports/share/applications"),
    ]
    for d in dirs:
        if not os.path.isdir(d):
            continue
        for path in sorted(glob.glob(os.path.join(d, "*.desktop"))):
            did = os.path.basename(path)
            cp = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                cp.read(path, encoding="utf-8")
                if "Desktop Entry" not in cp:
                    continue
                sec = cp["Desktop Entry"]
                if sec.get("Type", "") != "Application":
                    continue
                if sec.get("NoDisplay", "false").lower() == "true" or sec.get("Hidden", "false").lower() == "true":
                    apps.pop(did, None)
                    continue
                low_path = path.lower()
                is_fp_or_snap = ("flatpak" in low_path) or ("snap" in low_path)
                if not _desktop_exec_exists(sec, is_fp_or_snap):
                    continue
                name = sec.get("Name[pt_BR]") or sec.get("Name[pt]") or sec.get("Name") or did
                comment = sec.get("Comment[pt_BR]") or sec.get("Comment[pt]") or sec.get("Comment") or ""
                icon = sec.get("Icon", "application-x-executable")
                apps[did] = {
                    "id": did,
                    "name": name,
                    "comment": comment,
                    "icon": icon,
                    "path": path,
                    "type": "Flatpak" if "flatpak" in low_path else "Sistema",
                }
            except Exception:
                continue
    return sorted(apps.values(), key=lambda x: x["name"].lower())


def get_desktop_icon_visible(prop_name):
    if not re.match(r"^[a-zA-Z0-9_-]+$", str(prop_name)):
        return False
    rc, out, _ = run_cmd([
        "xfconf-query", "-c", "xfce4-desktop",
        "-p", f"/desktop-icons/file-icons/{prop_name}",
    ])
    if rc != 0:
        return False
    return out.strip().lower() == "true"


def set_desktop_icon_visible(prop_name, visible):
    if not re.match(r"^[a-zA-Z0-9_-]+$", str(prop_name)):
        return 1, "", "Propriedade inválida"
    return run_cmd([
        "xfconf-query", "-c", "xfce4-desktop",
        "-p", f"/desktop-icons/file-icons/{prop_name}",
        "-n", "-t", "bool",
        "-s", "true" if visible else "false",
    ])


def get_taskbar_autohide():
    rc, out, _ = run_cmd([
        "xfconf-query", "-c", "xfce4-panel",
        "-p", "/panels/panel-1/autohide-behavior",
    ])
    if rc != 0:
        return False
    try:
        return int(out.strip()) != 0
    except ValueError:
        return False


def set_taskbar_autohide(enabled):
    return run_cmd([
        "xfconf-query", "-c", "xfce4-panel",
        "-p", "/panels/panel-1/autohide-behavior",
        "-n", "-t", "int",
        "-s", "2" if enabled else "0",
    ])


def has_backlight():
    return bool(glob.glob("/sys/class/backlight/*"))


def get_brightness():
    """Retorna (percent, current_raw, max_raw) ou None se não houver backlight."""
    dirs = sorted(glob.glob("/sys/class/backlight/*"))
    if not dirs:
        return None
    for d in dirs:
        try:
            with open(os.path.join(d, "brightness"), "r", encoding="utf-8") as f:
                cur = int(f.read().strip())
            with open(os.path.join(d, "max_brightness"), "r", encoding="utf-8") as f:
                mx = int(f.read().strip())
            if mx > 0:
                return int(round(cur * 100.0 / mx)), cur, mx
        except (OSError, ValueError):
            continue
    helper = "/usr/sbin/xfpm-power-backlight-helper"
    if os.path.exists(helper):
        rc1, cur_s, _ = run_cmd([helper, "--get-brightness"])
        rc2, max_s, _ = run_cmd([helper, "--get-max-brightness"])
        if rc1 == 0 and rc2 == 0:
            try:
                cur, mx = int(cur_s), int(max_s)
                if mx > 0:
                    return int(round(cur * 100.0 / mx)), cur, mx
            except ValueError:
                pass
    return None


def set_brightness(percent):
    info = get_brightness()
    if not info:
        return 1, "", "Nenhum controle de brilho encontrado"
    _, _, mx = info
    pct = max(5, min(100, int(round(percent))))
    raw = max(1, int(round(mx * pct / 100.0)))
    helper = "/usr/sbin/xfpm-power-backlight-helper"
    if os.path.exists(helper):
        return run_cmd(["pkexec", helper, "--set-brightness", str(raw)], timeout=20)
    return 1, "", "xfpm-power-backlight-helper não encontrado"


def create_local_user(fullname, username, password, is_admin=False):
    fullname = (fullname or "").strip()
    username = (username or "").strip()
    if not fullname or any(ch in fullname for ch in (":", "\n", "\r", "\x00")):
        return 1, "", "Nome completo inválido (não pode conter ':' ou quebras de linha)"
    if not re.match(r"^[a-z_][a-z0-9_-]{0,31}$", username):
        return 1, "", "Nome de usuário inválido"
    if not password or any(ch in password for ch in ("\n", "\r", "\x00")):
        return 1, "", "Senha inválida"

    script = (
        'useradd -m -s /bin/bash -c "$1" -- "$2" || exit $?; '
        'chpasswd || { rc=$?; userdel -r -- "$2" >/dev/null 2>&1 || true; exit $rc; }; '
        'if [ "$3" = "1" ]; then '
        '  usermod -aG sudo -- "$2" || { rc=$?; userdel -r -- "$2" >/dev/null 2>&1 || true; exit $rc; }; '
        'fi'
    )
    rc, out, err = run_cmd(
        ["pkexec", "sh", "-c", script, "_", fullname, username, "1" if is_admin else "0"],
        timeout=600,
        input_text=f"{username}:{password}\n",
    )
    if rc == 0:
        return rc, out, err
    low = (err or "").lower()
    if rc in (126, 127) or "dismissed" in low or "not authorized" in low:
        return rc, out, "Operação cancelada ou sem permissão de administrador."
    if rc == 9 or "already exists" in low:
        return rc, out, "Já existe uma conta com este nome de usuário."
    if any(k in low for k in ("bad password", "too short", "dictionary", "simplistic", "weak", "longer")):
        return rc, out, "A senha escolhida é muito fraca. Escolha uma senha mais forte."
    if "invalid user name" in low:
        return rc, out, "Nome de usuário inválido."
    if "permission denied" in low:
        return rc, out, "Permissão negada para criar a conta."
    return rc, out, err or "Não foi possível criar a conta. Tente novamente."
