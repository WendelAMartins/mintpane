#!/usr/bin/env bash
set -euo pipefail

# Instala ou desfaz as melhorias de usabilidade Win11 (sem sudo, idempotente).
# Uso:
#   bash melhorias/instalar-melhorias.sh
#   bash melhorias/instalar-melhorias.sh --desfazer

if [[ "${EUID}" -eq 0 ]]; then
    echo "Erro: nao execute este script com sudo ou como root." >&2
    exit 1
fi

MODO="instalar"
for arg in "$@"; do
    case "$arg" in
        --desfazer)
            MODO="desfazer"
            ;;
        -h|--help)
            echo "Uso: $0 [--desfazer]"
            exit 0
            ;;
        *)
            echo "Opcao desconhecida: $arg" >&2
            exit 1
            ;;
    esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="$HOME/.local/bin"
SHARE_DIR="$HOME/.local/share/win11-melhorias"
AUTOSTART_DIR="$HOME/.config/autostart"
AUTOSTART_NUMLOCK="$AUTOSTART_DIR/win11-numlock.desktop"
AUTOSTART_CLIPMAN="$AUTOSTART_DIR/xfce4-clipman-plugin-autostart.desktop"
MARCA="# win11-melhorias"
ESTADO_JSON="$SHARE_DIR/xfconf-estado.json"

gerenciar_xfconf() {
    local acao="$1"
    python3 - "$acao" "$ESTADO_JSON" "$BIN_DIR" <<'PYEOF'
import json
import os
import shutil
import subprocess
import sys
import tempfile

acao, estado_path, bin_dir = sys.argv[1:4]

def xfget(canal, prop):
    r = subprocess.run(
        ["xfconf-query", "-c", canal, "-p", prop],
        capture_output=True,
        text=True,
        check=False,
        shell=False,
    )
    if r.returncode != 0:
        return None
    return r.stdout.rstrip("\n")

def xfset(canal, prop, tipo, valor):
    r = subprocess.run(
        ["xfconf-query", "-c", canal, "-p", prop, "-n", "-t", tipo, "-s", str(valor)],
        capture_output=True,
        text=True,
        check=False,
        shell=False,
    )
    return r.returncode == 0

def xfreset(canal, prop):
    subprocess.run(
        ["xfconf-query", "-c", canal, "-p", prop, "-r"],
        capture_output=True,
        text=True,
        check=False,
        shell=False,
    )

def salvar_estado(data):
    os.makedirs(os.path.dirname(estado_path), mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".xf-", suffix=".json", dir=os.path.dirname(estado_path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, estado_path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise

# Verificar conflito com <Primary>Escape existente
ctrl_esc = xfget("xfce4-keyboard-shortcuts", "/commands/custom/<Primary>Escape")
if acao == "instalar" and ctrl_esc is not None:
    print(f"Aviso: <Primary>Escape ja existe e sera mantido: {ctrl_esc}")

atalhos = [
    ("xfce4-keyboard-shortcuts", "/commands/custom/<Super>period", "string", os.path.join(bin_dir, "win11-emoji")),
    ("xfce4-keyboard-shortcuts", "/commands/custom/<Primary><Shift>Escape", "string",
     os.path.join(bin_dir, "win11-tarefas") if os.path.exists(os.path.join(bin_dir, "win11-tarefas")) else "xfce4-taskmanager"),
]
if shutil.which("xfce4-popup-clipman"):
    atalhos.append(("xfce4-keyboard-shortcuts", "/commands/custom/<Super>v", "string", "xfce4-popup-clipman"))
elif acao == "instalar":
    print("Aviso: xfce4-popup-clipman nao encontrado; atalho <Super>v nao foi configurado.")

# Propriedades do xfce4-clipman 1.6.5 (canal xfce4-panel)
clipman_props = [
    ("xfce4-panel", "/plugins/clipman/settings/max-texts-in-history", "uint", "25"),
    ("xfce4-panel", "/plugins/clipman/settings/save-on-quit", "bool", "false"),
    ("xfce4-panel", "/plugins/clipman/settings/add-primary-clipboard", "bool", "false"),
    ("xfce4-panel", "/plugins/clipman/tweaks/paste-on-activate", "uint", "1"),
    ("xfce4-panel", "/plugins/clipman/tweaks/popup-at-pointer", "bool", "true"),
]

if not shutil.which("xfconf-query"):
    print("Aviso: xfconf-query nao encontrado; pulando atalhos e clipman.")
    sys.exit(0)

if acao == "instalar":
    estado = {"props": {}}
    if os.path.isfile(estado_path):
        try:
            with open(estado_path, "r", encoding="utf-8") as fh:
                salvo = json.load(fh)
            if isinstance(salvo, dict) and isinstance(salvo.get("props"), dict):
                estado = salvo
        except (OSError, ValueError):
            pass

    for canal, prop, tipo, valor in atalhos + clipman_props:
        chave = f"{canal}::{prop}"
        atual = xfget(canal, prop)
        if chave not in estado["props"]:
            estado["props"][chave] = {
                "canal": canal,
                "prop": prop,
                "tipo": tipo,
                "existed": atual is not None,
                "old_value": atual,
                "our_value": str(valor),
            }
        else:
            estado["props"][chave]["our_value"] = str(valor)
        xfset(canal, prop, tipo, valor)

    salvar_estado(estado)
    print("Atalhos e opcoes do clipman configurados.")
else:
    if not os.path.isfile(estado_path):
        print("Nenhum estado anterior de atalhos/clipman encontrado.")
        sys.exit(0)
    with open(estado_path, "r", encoding="utf-8") as fh:
        estado = json.load(fh)
    props = estado.get("props", {})
    restaurados = 0
    mantidos = 0
    for _chave, info in props.items():
        canal = info.get("canal")
        prop = info.get("prop")
        tipo = info.get("tipo", "string")
        our_value = str(info.get("our_value", ""))
        if not canal or not prop:
            continue
        atual = xfget(canal, prop)
        if atual is None:
            continue
        if atual.lower() != our_value.lower():
            mantidos += 1
            continue
        if info.get("existed"):
            xfset(canal, prop, tipo, info.get("old_value", ""))
        else:
            xfreset(canal, prop)
        restaurados += 1
    try:
        os.remove(estado_path)
    except OSError:
        pass
    print(f"xfconf desfeito: {restaurados} restaurado(s)/removido(s), {mantidos} mantido(s).")
PYEOF
}

if [[ "$MODO" == "instalar" ]]; then
    mkdir -p "$BIN_DIR" "$SHARE_DIR" "$AUTOSTART_DIR"
    chmod 0700 "$SHARE_DIR"

    for f in win11-emoji win11-numlock; do
        cp -f "$SCRIPT_DIR/$f" "$BIN_DIR/$f"
        chmod 0755 "$BIN_DIR/$f"
    done

    for f in win11-emoji win11-numlock office.py ponto_restauracao.py; do
        cp -f "$SCRIPT_DIR/$f" "$SHARE_DIR/$f"
    done
    chmod 0755 "$SHARE_DIR/win11-emoji" "$SHARE_DIR/win11-numlock" "$SHARE_DIR/office.py" "$SHARE_DIR/ponto_restauracao.py"

    cat > "$AUTOSTART_NUMLOCK" <<EOF
[Desktop Entry]
Type=Application
Name=Num Lock Inteligente (Win11)
Comment=Liga o Num Lock no login somente se houver teclado externo com teclado numerico
Exec="$BIN_DIR/win11-numlock"
OnlyShowIn=XFCE;
Terminal=false
Hidden=false
EOF

    gerenciar_xfconf instalar

    # O pacote traz o inicio automatico do Clipman desligado (Hidden=true);
    # sem ele rodando, Win+V nao teria historico. Nao mexe se a pessoa ja tem o dela.
    if command -v xfce4-clipman >/dev/null 2>&1; then
        if [[ ! -e "$AUTOSTART_CLIPMAN" ]] || grep -qxF "$MARCA" "$AUTOSTART_CLIPMAN"; then
            cat > "$AUTOSTART_CLIPMAN" <<EOF
$MARCA
[Desktop Entry]
Type=Application
Name=Historico da area de transferencia
Exec=xfce4-clipman
Icon=xfce4-clipman-plugin
OnlyShowIn=XFCE;
Terminal=false
Hidden=false
EOF
        fi
        if [[ -n "${DISPLAY:-}" ]] && ! pgrep -u "$EUID" -x xfce4-clipman >/dev/null 2>&1; then
            setsid xfce4-clipman >/dev/null 2>&1 < /dev/null &
        fi
    fi
    echo "Melhorias instaladas com sucesso."
    echo "Obs.: para configurar o LibreOffice, execute (com ele fechado):"
    echo "  python3 $SHARE_DIR/office.py"
else
    gerenciar_xfconf desfazer
    rm -f "$AUTOSTART_NUMLOCK"
    if [[ -f "$AUTOSTART_CLIPMAN" ]] && grep -qxF "$MARCA" "$AUTOSTART_CLIPMAN"; then
        rm -f "$AUTOSTART_CLIPMAN"
        pkill -u "$EUID" -x xfce4-clipman 2>/dev/null || true
    fi
    rm -f "$BIN_DIR/win11-emoji" "$BIN_DIR/win11-numlock"
    rm -f "$SHARE_DIR/win11-emoji" "$SHARE_DIR/win11-numlock" "$SHARE_DIR/office.py" "$SHARE_DIR/ponto_restauracao.py"
    echo "Melhorias removidas. Seus pontos de restauracao e emojis recentes foram preservados."
fi
