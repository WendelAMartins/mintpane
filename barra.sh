#!/usr/bin/env bash
# Barra de tarefas propria, nova e completa na parte de baixo (modelo Win11), e tecla Print Screen.
# Sempre monta um painel proprio com IDs novos que nao colidem com os existentes,
# sem apagar plugins nem pastas launcher-* antigas (para o restaurar.sh voltar ao original).
# Reexecutar reaproveita os IDs gravados em ~/.local/share/win11-backup/painel-ids.env.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKUP_ROOT="$HOME/.local/share/win11-backup"
MANIFEST_FILE="$BACKUP_ROOT/manifest.txt"
PAINEL_ENV="$BACKUP_ROOT/painel-ids.env"

xf(){ xfconf-query -c "$1" -p "$2" -n -t "$3" -s "$4"; }
C="$HOME/.local/bin/win11-captura"
K="xfce4-keyboard-shortcuts"

xf "$K" "/commands/custom/Print" string "$C regiao"
xf "$K" "/commands/custom/<Super><Shift>s" string "$C regiao"
xf "$K" "/commands/custom/<Alt>Print" string "$C janela"
xf "$K" "/commands/custom/<Super>Print" string "$C tela"
xf "$K" "/commands/custom/<Shift>Print" string "$C tela"

[[ "${1:-}" == "--so-teclas" ]] && exit 0

trap 'env PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin:/usr/games" setsid xfce4-panel >/dev/null 2>&1 &' EXIT

# O painel precisa estar fechado: aberto, ele regrava a ordem antiga por cima.
# Repete o pedido porque um painel recem-aberto pode ainda nao estar ouvindo.
for _ in $(seq 40); do
    pgrep -x xfce4-panel >/dev/null || break
    xfce4-panel -q >/dev/null 2>&1 || true
    sleep 0.25
done
if pgrep -x xfce4-panel >/dev/null; then
    trap - EXIT
    echo "Erro: o painel nao fechou; barra mantida como estava." >&2
    exit 1
fi

mkdir -p "$BACKUP_ROOT"
touch "$MANIFEST_FILE"

python3 - "$SCRIPT_DIR" "$MANIFEST_FILE" "$PAINEL_ENV" <<'PYEOF'
import os
import re
import shutil
import subprocess
import sys

script_dir, manifest_path, painel_env_path = sys.argv[1:4]
home = os.environ.get("HOME", "")
panel_dir = os.path.join(home, ".config", "xfce4", "panel")
system_plugins_dir = "/usr/share/xfce4/panel/plugins"
gtk_css_src = os.path.join(script_dir, "gtk-user.css")
gtk_css_dst = os.path.join(home, ".config", "gtk-3.0", "gtk.css")


def plugin_available(name):
    return os.path.isfile(os.path.join(system_plugins_dir, f"{name}.desktop"))


def xf_run(args, check=False):
    env = os.environ.copy()
    env["LC_ALL"] = "C"
    return subprocess.run(
        ["xfconf-query", *args],
        capture_output=True,
        text=True,
        check=check,
        env=env,
    )


def xf_reset(prop, recursive=False):
    cmd = ["-c", "xfce4-panel", "-p", prop, "-r"]
    if recursive:
        cmd.append("-R")
    xf_run(cmd, check=False)


def xf_set(prop, ptype, val):
    xf_reset(prop, recursive=False)
    xf_run(["-c", "xfce4-panel", "-p", prop, "-n", "-t", ptype, "-s", str(val)], check=True)


def xf_set_array(prop, ptype, vals):
    if not vals:
        xf_reset(prop, recursive=False)
        return
    xf_reset(prop, recursive=False)
    cmd = ["-c", "xfce4-panel", "-p", prop, "-n", "-a"]
    for v in vals:
        cmd.extend(["-t", ptype, "-s", str(v)])
    xf_run(cmd, check=True)


def xf_get_array(prop):
    r = xf_run(["-c", "xfce4-panel", "-p", prop], check=False)
    if r.returncode != 0:
        return []
    out = []
    for line in r.stdout.splitlines():
        s = line.strip()
        if not s or s.startswith("Value is an array") or s.startswith("O valor é uma matriz"):
            continue
        out.append(s)
    return out


def existing_panel_ids():
    ids = set()
    for val in xf_get_array("/panels"):
        if val.isdigit():
            ids.add(int(val))
    r = xf_run(["-c", "xfce4-panel", "-p", "/panels", "-l"], check=False)
    if r.returncode == 0:
        for line in r.stdout.splitlines():
            m = re.match(r"/panels/panel-(\d+)(?:/|$)", line.strip())
            if m:
                ids.add(int(m.group(1)))
    return ids


def existing_plugin_ids(panel_ids):
    ids = set()
    r = xf_run(["-c", "xfce4-panel", "-p", "/plugins", "-l"], check=False)
    if r.returncode == 0:
        for line in r.stdout.splitlines():
            m = re.match(r"/plugins/plugin-(\d+)(?:/|$)", line.strip())
            if m:
                ids.add(int(m.group(1)))
    for pid in panel_ids:
        for val in xf_get_array(f"/panels/panel-{pid}/plugin-ids"):
            if val.isdigit():
                ids.add(int(val))
    if os.path.isdir(panel_dir):
        for name in os.listdir(panel_dir):
            m = re.fullmatch(r"launcher-(\d+)", name)
            if m:
                ids.add(int(m.group(1)))
    return ids


def load_env(path):
    data = {}
    if not os.path.isfile(path):
        return data
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            k, v = k.strip(), v.strip()
            if k and v:
                data[k] = v
    return data


def record_manifest(entry):
    existing = set()
    if os.path.isfile(manifest_path):
        with open(manifest_path, "r", encoding="utf-8") as fh:
            existing = {ln.strip() for ln in fh}
    if entry not in existing:
        with open(manifest_path, "a", encoding="utf-8") as fh:
            fh.write(entry + "\n")


def write_text(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(content)


def find_default_browser_desktop():
    if shutil.which("xdg-settings") is None:
        return None, None
    r = subprocess.run(
        ["xdg-settings", "get", "default-web-browser"],
        capture_output=True,
        text=True,
        check=False,
    )
    if r.returncode != 0:
        return None, None
    desktop_name = os.path.basename(r.stdout.strip())
    if not desktop_name or not desktop_name.endswith(".desktop"):
        return None, None
    search_dirs = [
        os.path.join(home, ".local", "share", "applications"),
        "/usr/local/share/applications",
        "/usr/share/applications",
    ]
    for sdir in search_dirs:
        candidate = os.path.join(sdir, desktop_name)
        if os.path.isfile(candidate):
            return desktop_name, candidate
    return None, None


def update_gtk_css(markers):
    if not os.path.isfile(gtk_css_src):
        return
    with open(gtk_css_src, "r", encoding="utf-8") as fh:
        template = fh.read()

    m = re.search(
        r"/\*\s*inicio win11\s*\*/.*?/\*\s*fim win11\s*\*/",
        template,
        flags=re.DOTALL,
    )
    block = m.group(0) if m else f"/* inicio win11 */\n{template.strip()}\n/* fim win11 */"

    missing_markers = [k for k, v in markers.items() if not v]
    for k, v in markers.items():
        if v:
            block = block.replace(k, str(v))

    # Remove regras ou seletores que referenciem marcadores sem ID (ex.: showdesktop ausente)
    for k in missing_markers:
        block = re.sub(
            r"(?m)^[^\n{}]*?" + re.escape(k) + r"[^\n{}]*?\{[^}]*\}\s*",
            "",
            block,
        )
        block = re.sub(
            r"(?m)^[^\n{}]*" + re.escape(k) + r"[^\n{}]*,\s*\n",
            "",
            block,
        )

    existing = ""
    if os.path.isfile(gtk_css_dst):
        with open(gtk_css_dst, "r", encoding="utf-8") as fh:
            existing = fh.read()

    marker_pat = re.compile(
        r"/\*\s*inicio win11\s*\*/.*?/\*\s*fim win11\s*\*/",
        flags=re.DOTALL,
    )
    if marker_pat.search(existing):
        new_css = marker_pat.sub(lambda _: block, existing, count=1)
    elif existing.strip():
        sep = "\n\n" if not existing.endswith("\n") else "\n"
        new_css = existing.rstrip("\n") + sep + block + "\n"
    else:
        new_css = block + "\n"

    write_text(gtk_css_dst, new_css)
    record_manifest(".config/gtk-3.0/gtk.css")


saved = load_env(painel_env_path)
known_panels = existing_panel_ids()
known_plugins = existing_plugin_ids(known_panels)

# Inclui IDs salvos para garantir que novas alocacoes nao colidam com eles
for k, v in saved.items():
    if not v.isdigit():
        continue
    if k == "ID_PANEL":
        known_panels.add(int(v))
    elif k.startswith("ID_"):
        known_plugins.add(int(v))

# Reaproveita ID_PANEL salvo (evita criar um segundo painel ao reexecutar)
if saved.get("ID_PANEL", "").isdigit():
    panel_id = int(saved["ID_PANEL"])
else:
    panel_id = (max(known_panels) + 1) if known_panels else 1
    known_panels.add(panel_id)
record_manifest(f"PANEL:{panel_id}")

used_plugin_ids = set()


def get_or_alloc(env_key):
    raw = saved.get(env_key, "")
    if raw.isdigit():
        pid = int(raw)
        if pid not in used_plugin_ids:
            used_plugin_ids.add(pid)
            known_plugins.add(pid)
            record_manifest(f"PLUGIN:{pid}")
            return pid
    nid = (max(known_plugins) + 1) if known_plugins else 1
    known_plugins.add(nid)
    used_plugin_ids.add(nid)
    record_manifest(f"PLUGIN:{nid}")
    return nid


def setup_launcher(pid, desktop_name, content):
    ldir = os.path.join(panel_dir, f"launcher-{pid}")
    os.makedirs(ldir, exist_ok=True)
    write_text(os.path.join(ldir, desktop_name), content)
    record_manifest(f".config/xfce4/panel/launcher-{pid}")
    xf_set(f"/plugins/plugin-{pid}", "string", "launcher")
    xf_set_array(f"/plugins/plugin-{pid}/items", "string", [desktop_name])


def read_src_or_default(rel_path, default_content):
    src = os.path.join(script_dir, rel_path)
    if os.path.isfile(src):
        with open(src, "r", encoding="utf-8") as fh:
            return fh.read().replace("@HOME@", home)
    return default_content.replace("@HOME@", home)


plugin_order = []
env_data = {"ID_PANEL": str(panel_id)}
if saved.get("ID_BROWSER", "").isdigit():
    env_data["ID_BROWSER"] = saved["ID_BROWSER"]

# 1. Separador esquerdo (controla alinhamento esquerda/centro)
if plugin_available("separator"):
    sep_left_id = get_or_alloc("ID_SEP_LEFT")
    xf_set(f"/plugins/plugin-{sep_left_id}", "string", "separator")
    xf_set(f"/plugins/plugin-{sep_left_id}/expand", "bool", "false")
    xf_set(f"/plugins/plugin-{sep_left_id}/style", "int", "0")
    plugin_order.append(sep_left_id)
    env_data["ID_SEP_LEFT"] = str(sep_left_id)

# 2. Lancadores fixados (Iniciar, Pesquisar, Explorador de Arquivos, navegador padrao, Configuracoes)
start_id = None
if plugin_available("launcher"):
    start_id = get_or_alloc("ID_START")
    start_desktop = read_src_or_default(
        os.path.join("applications", "win11-start.desktop"),
        """[Desktop Entry]
Type=Application
Name=Iniciar
Comment=Menu Iniciar do Windows 11
Exec=@HOME@/.local/bin/win11-start
Icon=@HOME@/.local/share/icons/win11-start.svg
Terminal=false
StartupNotify=false
NoDisplay=true
Categories=Utility;
""",
    )
    setup_launcher(start_id, "win11-start.desktop", start_desktop)
    plugin_order.append(start_id)
    env_data["ID_START"] = str(start_id)

    search_id = get_or_alloc("ID_SEARCH")
    search_desktop = f"""[Desktop Entry]
Type=Application
Name=Pesquisar
Name[pt_BR]=Pesquisar
Comment=Pesquisar aplicativos e arquivos
Comment[pt_BR]=Pesquisar aplicativos e arquivos
Exec="{home}/.local/bin/win11-start"
Icon=system-search-symbolic
Terminal=false
StartupNotify=false
NoDisplay=true
Categories=Utility;
"""
    setup_launcher(search_id, "search.desktop", search_desktop)
    plugin_order.append(search_id)
    env_data["ID_SEARCH"] = str(search_id)

    files_id = get_or_alloc("ID_FILES")
    explorer_desktop = f"""[Desktop Entry]
Type=Application
Name=Explorador de Arquivos
Name[pt_BR]=Explorador de Arquivos
Comment=Abrir discos, pastas e dispositivos conectados
Comment[pt_BR]=Abrir discos, pastas e dispositivos conectados
Exec="{home}/.local/bin/win11-este-computador"
Icon=system-file-manager
Terminal=false
StartupNotify=true
Categories=System;Core;GTK;FileTools;FileManager;
"""
    setup_launcher(files_id, "explorer.desktop", explorer_desktop)
    plugin_order.append(files_id)
    env_data["ID_FILES"] = str(files_id)

    browser_name, browser_src = find_default_browser_desktop()
    if browser_name and browser_src:
        browser_id = get_or_alloc("ID_BROWSER")
        with open(browser_src, "r", encoding="utf-8", errors="ignore") as fh:
            browser_content = fh.read()
        setup_launcher(browser_id, browser_name, browser_content)
        plugin_order.append(browser_id)
        env_data["ID_BROWSER"] = str(browser_id)

    settings_id = get_or_alloc("ID_SETTINGS")
    settings_desktop = f"""[Desktop Entry]
Type=Application
Name=Configurações
Name[pt_BR]=Configurações
Comment=Configurações do sistema
Comment[pt_BR]=Configurações do sistema
Exec="{home}/.local/bin/win11-settings"
Icon=preferences-system
Terminal=false
StartupNotify=true
Categories=Settings;System;
"""
    setup_launcher(settings_id, "settings.desktop", settings_desktop)
    plugin_order.append(settings_id)
    env_data["ID_SETTINGS"] = str(settings_id)

# 3. Lista de janelas (tasklist)
tasklist_id = None
if plugin_available("tasklist"):
    tasklist_id = get_or_alloc("ID_TASKLIST")
    xf_set(f"/plugins/plugin-{tasklist_id}", "string", "tasklist")
    xf_set(f"/plugins/plugin-{tasklist_id}/flat-buttons", "bool", "true")
    xf_set(f"/plugins/plugin-{tasklist_id}/grouping", "int", "1")
    xf_set(f"/plugins/plugin-{tasklist_id}/middle-click", "int", "1")
    xf_set(f"/plugins/plugin-{tasklist_id}/show-handle", "bool", "false")
    xf_set(f"/plugins/plugin-{tasklist_id}/show-labels", "bool", "false")
    xf_set(f"/plugins/plugin-{tasklist_id}/sort-order", "int", "4")
    plugin_order.append(tasklist_id)
    env_data["ID_TASKLIST"] = str(tasklist_id)

# 4. Separador direito (empurra bandeja e relogio para a direita)
if plugin_available("separator"):
    sep_right_id = get_or_alloc("ID_SEP_RIGHT")
    xf_set(f"/plugins/plugin-{sep_right_id}", "string", "separator")
    xf_set(f"/plugins/plugin-{sep_right_id}/expand", "bool", "true")
    xf_set(f"/plugins/plugin-{sep_right_id}/style", "int", "0")
    plugin_order.append(sep_right_id)
    env_data["ID_SEP_RIGHT"] = str(sep_right_id)

# 5. Bandeja do sistema (systray)
if plugin_available("systray"):
    systray_id = get_or_alloc("ID_SYSTRAY")
    xf_set(f"/plugins/plugin-{systray_id}", "string", "systray")
    xf_set_array(
        f"/plugins/plugin-{systray_id}/hidden-items",
        "string",
        ["Claude_status_icon_1", "blueman"],
    )
    xf_set(f"/plugins/plugin-{systray_id}/icon-size", "int", "18")
    xf_set(f"/plugins/plugin-{systray_id}/show-frame", "bool", "false")
    xf_set(f"/plugins/plugin-{systray_id}/single-row", "bool", "true")
    xf_set(f"/plugins/plugin-{systray_id}/square-icons", "bool", "true")
    plugin_order.append(systray_id)
    env_data["ID_SYSTRAY"] = str(systray_id)

# 6. Indicadores (xapp, som, energia)
if plugin_available("xapp-status-plugin"):
    xapp_id = get_or_alloc("ID_XAPP_STATUS")
    xf_set(f"/plugins/plugin-{xapp_id}", "string", "xapp-status-plugin")
    plugin_order.append(xapp_id)
    env_data["ID_XAPP_STATUS"] = str(xapp_id)

if plugin_available("pulseaudio"):
    pulse_id = get_or_alloc("ID_PULSEAUDIO")
    xf_set(f"/plugins/plugin-{pulse_id}", "string", "pulseaudio")
    xf_set(f"/plugins/plugin-{pulse_id}/enable-keyboard-shortcuts", "bool", "true")
    xf_set(f"/plugins/plugin-{pulse_id}/enable-mpris", "bool", "true")
    xf_set(f"/plugins/plugin-{pulse_id}/mixer-command", "string", "pavucontrol")
    xf_set(f"/plugins/plugin-{pulse_id}/show-notifications", "bool", "false")
    plugin_order.append(pulse_id)
    env_data["ID_PULSEAUDIO"] = str(pulse_id)

if plugin_available("power-manager-plugin"):
    power_id = get_or_alloc("ID_POWER_MANAGER")
    xf_set(f"/plugins/plugin-{power_id}", "string", "power-manager-plugin")
    plugin_order.append(power_id)
    env_data["ID_POWER_MANAGER"] = str(power_id)

# 7. Relogio (hora sobre data)
clock_id = None
if plugin_available("clock"):
    clock_id = get_or_alloc("ID_CLOCK")
    xf_set(f"/plugins/plugin-{clock_id}", "string", "clock")
    xf_set(f"/plugins/plugin-{clock_id}/digital-date-font", "string", "Noto Sans 9")
    xf_set(f"/plugins/plugin-{clock_id}/digital-date-format", "string", "%d/%m/%Y")
    xf_set(f"/plugins/plugin-{clock_id}/digital-layout", "int", "1")
    xf_set(f"/plugins/plugin-{clock_id}/digital-time-font", "string", "Noto Sans 9")
    xf_set(f"/plugins/plugin-{clock_id}/digital-time-format", "string", "%H:%M")
    xf_set(f"/plugins/plugin-{clock_id}/mode", "int", "2")
    plugin_order.append(clock_id)
    env_data["ID_CLOCK"] = str(clock_id)

# 8. Notificacoes
if plugin_available("notification-plugin"):
    notif_id = get_or_alloc("ID_NOTIFICATION")
    xf_set(f"/plugins/plugin-{notif_id}", "string", "notification-plugin")
    plugin_order.append(notif_id)
    env_data["ID_NOTIFICATION"] = str(notif_id)

# Propriedades do painel proprio na parte de baixo (identico ao modelo)
pbase = f"/panels/panel-{panel_id}"
xf_set("/configver", "int", "2")
xf_set(f"{pbase}/autohide-behavior", "int", "0")
xf_set(f"{pbase}/background-alpha", "int", "95")
xf_set(f"{pbase}/background-style", "int", "0")
xf_set(f"{pbase}/enter-opacity", "int", "100")
xf_set(f"{pbase}/icon-size", "int", "24")
xf_set(f"{pbase}/leave-opacity", "int", "100")
xf_set(f"{pbase}/length", "int", "100")
xf_set(f"{pbase}/position", "string", "p=10;x=0;y=0")
xf_set(f"{pbase}/position-locked", "bool", "true")
xf_set(f"{pbase}/size", "int", "44")
xf_set_array(f"{pbase}/plugin-ids", "int", plugin_order)

# Deixa /panels SOMENTE com o nosso painel (nao apaga plugins nem pastas launcher-* antigas)
xf_set_array("/panels", "int", [panel_id])

# Grava IDs para reaproveitamento em reexecucoes e para o app Configuracoes
env_lines = [f"{k}={v}" for k, v in env_data.items()]
write_text(painel_env_path, "\n".join(env_lines) + "\n")

# Gera/atualiza apenas o bloco win11 em ~/.config/gtk-3.0/gtk.css com os IDs novos
update_gtk_css(
    {
        "@ID_INICIO@": str(start_id) if start_id is not None else "",
        "@ID_TASKLIST@": str(tasklist_id) if tasklist_id is not None else "",
        "@ID_CLOCK@": str(clock_id) if clock_id is not None else "",
        "@ID_SHOWDESKTOP@": "",
    }
)
PYEOF