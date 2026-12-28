#!/bin/bash
# Ajustes sem sudo. --desfazer volta ao que era.
# Uso:
#   bash otimizar-usuario.sh               ajusta AV1 no Firefox
#   bash otimizar-usuario.sh --desempenho  aplica tambem perfil leve do XFWM4 e autostarts pesados
#   bash otimizar-usuario.sh --desfazer    desfaz tudo
set -euo pipefail
INI="// inicio win11-otimizar"; FIM="// fim win11-otimizar"
MARCA_AUTO="# win11-otimizar-desempenho"
STATE_DIR="$HOME/.local/share/win11-otimizar"
STATE_JSON="$STATE_DIR/xfwm4-estado.json"
AUTOSTART_DIR="$HOME/.config/autostart"

MODO="padrao"
for arg in "$@"; do
    case "$arg" in
        --desfazer) MODO="desfazer" ;;
        --desempenho) MODO="desempenho" ;;
        -h|--help)
            echo "Uso: $0 [--desempenho | --desfazer]"
            exit 0
            ;;
        *)
            echo "Opcao desconhecida: $arg" >&2
            exit 1
            ;;
    esac
done

firefox_aberto() {
    pgrep -u "$(id -u)" -x 'firefox|firefox-bin|firefox-esr' >/dev/null 2>&1
}

tem_av1_hardware() {
    if command -v vainfo >/dev/null 2>&1 && vainfo 2>/dev/null | grep -qi 'VAProfileAV1'; then
        return 0
    fi
    grep -qE 'Intel.*(1[1-9]th Gen|Core\(TM\) Ultra|N[1-3][0-9]{2}\b)|Ryzen [3579] (PRO )?[6-9][0-9]{3}' /proc/cpuinfo
}

if [[ "$MODO" == "desfazer" ]] && firefox_aberto; then
    echo "Feche o Firefox e rode de novo." >&2
    exit 1
fi

shopt -s nullglob
for perfil in \
    "$HOME"/.mozilla/firefox/*/prefs.js \
    "$HOME"/.var/app/org.mozilla.firefox/.mozilla/firefox/*/prefs.js; do
    u="$(dirname "$perfil")/user.js"
    [[ -f "$u" ]] && sed -i "\#^$INI#,\#^$FIM#d" "$u"
    if [[ "$MODO" == "desfazer" ]]; then
        [[ -f "$u" && ! -s "$u" ]] && rm -f "$u"
        sed -i '/"media.av1.enabled", false/d' "$perfil"
    elif ! tem_av1_hardware; then
        printf '%s\n%s\n%s\n' "$INI" 'user_pref("media.av1.enabled", false);' "$FIM" >> "$u"
    fi
done

aplicar_xfwm4_leve() {
    command -v xfconf-query >/dev/null 2>&1 || return 0
    python3 - "$STATE_JSON" <<'PYEOF'
import json, os, subprocess, sys
state_path = sys.argv[1]
props = [
    ("xfwm4", "/general/show_frame_shadow", "bool", "false"),
    ("xfwm4", "/general/show_popup_shadow", "bool", "false"),
    ("xfwm4", "/general/cycle_preview", "bool", "false"),
    ("xfwm4", "/general/workspace_count", "int", "2"),
]
def xfget(c, p):
    r = subprocess.run(["xfconf-query", "-c", c, "-p", p], capture_output=True, text=True)
    return r.stdout.rstrip("\n") if r.returncode == 0 else None
def xfset(c, p, t, v):
    subprocess.run(["xfconf-query", "-c", c, "-p", p, "-n", "-t", t, "-s", str(v)], capture_output=True)
estado = {}
if os.path.isfile(state_path):
    try:
        with open(state_path, "r", encoding="utf-8") as fh:
            estado = json.load(fh)
    except (OSError, ValueError):
        estado = {}
for c, p, t, v in props:
    k = f"{c}::{p}"
    if k not in estado:
        old = xfget(c, p)
        estado[k] = {"canal": c, "prop": p, "tipo": t, "existed": old is not None, "old": old}
    xfset(c, p, t, v)
os.makedirs(os.path.dirname(state_path), mode=0o700, exist_ok=True)
with open(state_path, "w", encoding="utf-8") as fh:
    json.dump(estado, fh, indent=2)
PYEOF
}

desfazer_xfwm4_leve() {
    [[ -f "$STATE_JSON" ]] || return 0
    command -v xfconf-query >/dev/null 2>&1 || return 0
    python3 - "$STATE_JSON" <<'PYEOF'
import json, os, subprocess, sys
state_path = sys.argv[1]
try:
    with open(state_path, "r", encoding="utf-8") as fh:
        estado = json.load(fh)
except (OSError, ValueError):
    sys.exit(0)
for info in estado.values():
    c, p, t = info["canal"], info["prop"], info["tipo"]
    if info.get("existed") and info.get("old") is not None:
        subprocess.run(["xfconf-query", "-c", c, "-p", p, "-n", "-t", t, "-s", str(info["old"])], capture_output=True)
    else:
        subprocess.run(["xfconf-query", "-c", c, "-p", p, "-r"], capture_output=True)
try:
    os.remove(state_path)
except OSError:
    pass
PYEOF
}

desativar_autostart() {
    local nome="$1"
    local dst="$AUTOSTART_DIR/$nome"
    if [[ ! -e "$dst" ]] || grep -qxF "$MARCA_AUTO" "$dst" 2>/dev/null; then
        mkdir -p "$AUTOSTART_DIR"
        printf '%s\n[Desktop Entry]\nHidden=true\n' "$MARCA_AUTO" > "$dst"
    fi
}

if [[ "$MODO" == "desempenho" ]]; then
    aplicar_xfwm4_leve
    # Servicos residentes pesados do Linux Mint (podem ser abertos manualmente quando precisar)
    desativar_autostart "mintupdate-launcher.desktop"
    desativar_autostart "mintreport-tray.desktop"
    # Bluetooth so e desligado automaticamente quando nao ha adaptador presente
    if [[ ! -d /sys/class/bluetooth ]] || [[ -z "$(ls -A /sys/class/bluetooth 2>/dev/null || true)" ]]; then
        desativar_autostart "blueman-applet.desktop"
    fi
    echo "Perfil de desempenho aplicado (reinicie a sessao para liberar toda a RAM)."
elif [[ "$MODO" == "desfazer" ]]; then
    desfazer_xfwm4_leve
    for nome in mintupdate-launcher.desktop mintreport-tray.desktop blueman-applet.desktop; do
        dst="$AUTOSTART_DIR/$nome"
        if [[ -f "$dst" ]] && grep -qxF "$MARCA_AUTO" "$dst" 2>/dev/null; then
            rm -f "$dst"
        fi
    done
    echo "Otimizacoes de usuario desfeitas."
else
    echo "Pronto."
fi
