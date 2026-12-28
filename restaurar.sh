#!/usr/bin/env bash
set -euo pipefail

# Restaura exatamente o estado original salvo em ~/.local/share/win11-backup/original
# e remove apenas o que o instalador criou (via manifesto), sem apagar dados do usuario.
# Uso: ./restaurar.sh [--sim]

ASSUMIR_SIM=0
for arg in "$@"; do
    case "$arg" in
        --sim)
            ASSUMIR_SIM=1
            ;;
        -h|--help)
            echo "Uso: $0 [--sim]"
            echo "  --sim  Nao pede confirmacao antes de restaurar."
            exit 0
            ;;
        *)
            echo "Opcao desconhecida: $arg" >&2
            echo "Uso: $0 [--sim]" >&2
            exit 1
            ;;
    esac
done

if [[ "${EUID}" -eq 0 ]]; then
    echo "Erro: nao execute restaurar.sh com sudo ou como root." >&2
    exit 1
fi

BACKUP_ROOT="$HOME/.local/share/win11-backup"
BACKUP_DIR="$BACKUP_ROOT/original"
ESTADO_FILE="$BACKUP_DIR/estado.txt"
MANIFEST_FILE="$BACKUP_ROOT/manifest.txt"
PRE_BACKUP="$BACKUP_ROOT/antes-de-restaurar"

if [[ ! -d "$BACKUP_DIR" || ! -f "$BACKUP_DIR/completo" || ! -f "$ESTADO_FILE" ]]; then
    echo "Erro: backup original valido nao encontrado em: $BACKUP_DIR" >&2
    echo "Nada foi alterado." >&2
    exit 1
fi

# Remove caminho relativo dentro de $HOME com validacao de seguranca
remover_rel_home() {
    local rel="$1"
    if [[ -z "$rel" || "$rel" == /* || "$rel" == *".."* || "$rel" == "." ]]; then
        echo "Aviso: ignorando caminho inseguro no manifesto: '$rel'" >&2
        return 0
    fi
    local alvo="$HOME/$rel"
    if [[ -e "$alvo" || -L "$alvo" ]]; then
        if [[ -d "$alvo" && ! -L "$alvo" ]]; then
            rm -rf "$alvo"
        else
            rm -f "$alvo"
        fi
    fi
}

echo "Este script vai restaurar exatamente o estado salvo em:"
echo "  $BACKUP_DIR"
echo
echo "E vai remover apenas os arquivos/diretorios criados pelo instalador"
echo "(registrados em estado.txt e manifest.txt), sem apagar seus dados pessoais."
echo

if [[ "$ASSUMIR_SIM" -eq 0 ]]; then
    read -r -p "Confirmar restauracao? [s/N]: " RESP
    case "${RESP:-N}" in
        s|S|sim|SIM)
            ;;
        *)
            echo "Restauracao cancelada."
            exit 0
            ;;
    esac
fi

# Guarda copia rapida do estado atual em ~/.local/share/win11-backup/antes-de-restaurar
echo "[0/4] Salvando copia do estado atual em: $PRE_BACKUP"
if [[ -d "$PRE_BACKUP" ]]; then
    case "$PRE_BACKUP" in
        "$HOME/.local/share/win11-backup/antes-de-restaurar")
            rm -rf "$PRE_BACKUP"
            ;;
    esac
fi
mkdir -p "$PRE_BACKUP"
[[ -d "$HOME/.config/xfce4/panel" ]] && cp -a "$HOME/.config/xfce4/panel" "$PRE_BACKUP/panel" || true
[[ -d "$HOME/.config/xfce4/xfconf/xfce-perchannel-xml" ]] && cp -a "$HOME/.config/xfce4/xfconf/xfce-perchannel-xml" "$PRE_BACKUP/xfce-perchannel-xml" || true
[[ -f "$HOME/.config/gtk-3.0/gtk.css" ]] && cp -a "$HOME/.config/gtk-3.0/gtk.css" "$PRE_BACKUP/gtk.css" || true
[[ -f "$HOME/.config/Thunar/uca.xml" ]] && cp -a "$HOME/.config/Thunar/uca.xml" "$PRE_BACKUP/uca.xml" || true
[[ -f "$HOME/.config/xfce4/helpers.rc" ]] && cp -a "$HOME/.config/xfce4/helpers.rc" "$PRE_BACKUP/helpers.rc" || true

# Fecha o painel antes de alterar arquivos/xfconf para que nao regrave o estado ao sair
PANEL_FECHADO=0
reabrir_painel() {
    if [[ "$PANEL_FECHADO" -eq 1 ]]; then
        PANEL_FECHADO=0
        if command -v xfce4-panel >/dev/null 2>&1; then
            setsid xfce4-panel >/dev/null 2>&1 &
        fi
    fi
}
trap reabrir_painel EXIT

if command -v xfce4-panel >/dev/null 2>&1; then
    xfce4-panel -q >/dev/null 2>&1 || true
    PANEL_FECHADO=1
    for _ in $(seq 20); do
        if ! pgrep -x xfce4-panel >/dev/null 2>&1; then
            break
        fi
        sleep 0.2
    done
fi

# Encerra o menu Iniciar residente (so se o processo for mesmo ele)
START_PID_FILE="${XDG_RUNTIME_DIR:+$XDG_RUNTIME_DIR/win11-start.residente}"
START_PID_FILE="${START_PID_FILE:-$HOME/.cache/win11-start/win11-start.residente}"
if [[ -r "$START_PID_FILE" ]]; then
    START_PID="$(tr -cd '0-9' < "$START_PID_FILE")"
    if [[ -n "$START_PID" ]] && tr '\0' ' ' < "/proc/$START_PID/cmdline" 2>/dev/null | grep -c 'win11_start.*--residente' >/dev/null; then
        kill "$START_PID" 2>/dev/null || true
    fi
fi

echo "[1/4] Restaurando arquivos e removendo o que foi criado pelo instalador..."

# 1a. Restaura tudo que existia e remove o que estava ausente antes da instalacao
while IFS= read -r linha || [[ -n "$linha" ]]; do
    [[ -n "$linha" ]] || continue
    case "$linha" in
        EXISTS:*)
            rel="${linha#EXISTS:}"
            # Canais xfconf sao restaurados via xfconf-query na etapa [2/4]
            if [[ "$rel" == .config/xfce4/xfconf/xfce-perchannel-xml/*.xml ]]; then
                continue
            fi
            src="$BACKUP_DIR/files/$rel"
            dst="$HOME/$rel"
            if [[ -z "$rel" || "$rel" == /* || "$rel" == *".."* ]]; then
                echo "Aviso: caminho invalido em estado.txt: '$rel'" >&2
                continue
            fi
            if [[ -e "$src" || -L "$src" ]]; then
                # Um link no destino e trocado, nunca seguido
                if [[ -L "$dst" ]]; then
                    rm -f "$dst"
                elif [[ -d "$dst" ]]; then
                    rm -rf "$dst"
                fi
                mkdir -p "$(dirname "$dst")"
                cp -a "$src" "$dst"
            fi
            ;;
        ABSENT:*)
            rel="${linha#ABSENT:}"
            if [[ "$rel" == .config/xfce4/xfconf/xfce-perchannel-xml/*.xml ]]; then
                continue
            fi
            remover_rel_home "$rel"
            ;;
        EXTRA_EXISTS:*)
            resto="${linha#EXTRA_EXISTS:}"
            key="${resto%%:*}"
            abs="${resto#*:}"
            src="$BACKUP_DIR/extra/$key"
            if [[ -z "$key" || "$key" == *"/"* || "$key" == *".."* || "$abs" != "$HOME/"* || "$abs" == *"/../"* || "$abs" == *"/.." ]]; then
                echo "Aviso: caminho invalido em estado.txt: '$abs'" >&2
                continue
            fi
            if [[ -e "$src" ]]; then
                mkdir -p "$(dirname "$abs")"
                if [[ -L "$abs" ]]; then rm -f "$abs"; fi
                cp -a --remove-destination "$src" "$abs"
            fi
            ;;
        EXTRA_ABSENT:*)
            resto="${linha#EXTRA_ABSENT:}"
            abs="${resto#*:}"
            # So remove se for o atalho conhecido dentro de $HOME
            if [[ -n "$abs" && "$abs" == "$HOME/"* && -f "$abs" ]]; then
                rm -f "$abs"
            fi
            ;;
    esac
done < "$ESTADO_FILE"

# 1b. Remove itens adicionais registrados no manifesto (que nao estavam no backup original)
if [[ -f "$MANIFEST_FILE" ]]; then
    while IFS= read -r entry || [[ -n "$entry" ]]; do
        [[ -n "$entry" ]] || continue
        case "$entry" in
            PLUGIN:*|PANEL:*)
                # Tratado na etapa [2/4] via xfconf-query
                continue
                ;;
            *)
                # So remove se NAO estava marcado como EXISTS no estado original
                if ! grep -qxF "EXISTS:${entry}" "$ESTADO_FILE" 2>/dev/null; then
                    remover_rel_home "$entry"
                fi
                ;;
        esac
    done < "$MANIFEST_FILE"
fi

# Regravar o tema todo pode derrubar o xfsettingsd (tema, atalhos, teclado)
AJUSTES_RODANDO=0
if pgrep -u "$(id -u)" -x xfsettingsd >/dev/null 2>&1; then AJUSTES_RODANDO=1; fi

echo "[2/4] Restaurando propriedades xfconf a partir do backup original (sem matar xfconfd)..."

XFCONF_SRC="$BACKUP_DIR/files/.config/xfce4/xfconf/xfce-perchannel-xml"

if command -v xfconf-query >/dev/null 2>&1 && command -v python3 >/dev/null 2>&1; then
    python3 - "$XFCONF_SRC" "$MANIFEST_FILE" <<'PYEOF'
import os
import subprocess
import sys
import xml.etree.ElementTree as ET

xml_dir, manifest_path = sys.argv[1:3]

CHANNELS = (
    "pointers",
    "xsettings",
    "xfwm4",
    "thunar",
    "xfce4-desktop",
    "xfce4-keyboard-shortcuts",
    "xfce4-terminal",
    "xfce4-panel",
    "xfce4-session",
)


def run_xfconf(args):
    subprocess.run(
        ["xfconf-query", *args],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def collect_props(node, prefix=""):
    """Retorna lista de (path, node) para todas as propriedades folha ou array do XML."""
    items = []
    for child in node:
        if child.tag != "property":
            continue
        name = child.attrib.get("name", "")
        path = f"{prefix}/{name}" if prefix else f"/{name}"
        ptype = child.attrib.get("type", "")
        if ptype == "empty":
            items.extend(collect_props(child, path))
        else:
            items.append((path, child))
            # ex.: /panels e uma lista e tambem tem /panels/panel-1 dentro
            items.extend(collect_props(child, path))
    return items


# 1. Remove paineis e plugins criados pelo instalador (registrados como PANEL:<id> / PLUGIN:<id>)
created_panels = []
created_plugins = []
if os.path.isfile(manifest_path):
    with open(manifest_path, "r", encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if s.startswith("PANEL:"):
                pid = s.split(":", 1)[1].strip()
                if pid.isdigit():
                    created_panels.append(pid)
            elif s.startswith("PLUGIN:"):
                pid = s.split(":", 1)[1].strip()
                if pid.isdigit():
                    created_plugins.append(pid)

for pid in created_panels:
    run_xfconf(["-c", "xfce4-panel", "-p", f"/panels/panel-{pid}", "-r", "-R"])

for pid in created_plugins:
    run_xfconf(["-c", "xfce4-panel", "-p", f"/plugins/plugin-{pid}", "-r", "-R"])

# 2. Restaura todas as propriedades presentes no backup original de cada canal
for channel in CHANNELS:
    xml_path = os.path.join(xml_dir, f"{channel}.xml")
    # O que nao existia antes volta ao padrao do sistema
    # (o instalador espera o xfconfd gravar o XML antes de copiar)
    if not os.path.isdir(os.path.join(xml_dir, "../../../../../xfconf-lista")):
        originais = None
    else:
        originais = set()
        if os.path.isfile(xml_path):
            try:
                originais = {p for p, _ in collect_props(ET.parse(xml_path).getroot())}
            except ET.ParseError:
                originais = None
    lista = subprocess.run(
        ["xfconf-query", "-c", channel, "-l"],
        check=False, capture_output=True, text=True,
    ).stdout.splitlines()
    for prop in lista:
        if originais is not None and prop.startswith("/") and prop not in originais:
            run_xfconf(["-c", channel, "-p", prop, "-r"])
    if not os.path.isfile(xml_path):
        continue
    try:
        root = ET.parse(xml_path).getroot()
    except ET.ParseError as exc:
        print(f"Aviso: erro ao ler {xml_path}: {exc}", file=sys.stderr)
        continue

    for prop, node in collect_props(root):
        ptype = node.attrib.get("type", "")
        if ptype == "array":
            values = [c for c in node if c.tag == "value"]
            if not values:
                run_xfconf(["-c", channel, "-p", prop, "-r"])
                continue
            cmd = ["-c", channel, "-p", prop, "-n", "-a"]
            for v in values:
                vtype = v.attrib.get("type", "string")
                vval = v.attrib.get("value", "")
                cmd.extend(["-t", vtype, "-s", vval])
            run_xfconf(["-c", channel, "-p", prop, "-r"])
            run_xfconf(cmd)
        elif ptype:
            pval = node.attrib.get("value", "")
            run_xfconf(["-c", channel, "-p", prop, "-r"])
            run_xfconf(["-c", channel, "-p", prop, "-n", "-t", ptype, "-s", pval])
PYEOF
else
    echo "Aviso: xfconf-query ou python3 nao encontrado; pulando restauracao xfconf." >&2
fi

# Garante que nenhuma entrada Failsafe de sessao fique apontando para win11-explorer
if command -v xfconf-query >/dev/null 2>&1; then
    for i in 0 1 2 3 4 5 6 7; do
        p="/sessions/Failsafe/Client${i}_Command"
        if xfconf-query -c xfce4-session -p "$p" 2>/dev/null | grep '/win11-explorer$' >/dev/null; then
            xfconf-query -c xfce4-session -p "$p" -r || true
        fi
    done
fi

if [[ "$AJUSTES_RODANDO" -eq 1 ]]; then
    sleep 1
    if ! pgrep -u "$(id -u)" -x xfsettingsd >/dev/null 2>&1; then
        setsid xfsettingsd >/dev/null 2>&1 < /dev/null &
    fi
fi

echo "[3/4] Atualizando servicos e cache de aplicativos..."

# Encerra servico win11-explorer se estiver ativo
if command -v pkill >/dev/null 2>&1; then
    pkill -u "$USER" -f "$HOME/.local/bin/win11-explorer" 2>/dev/null || true
fi

if command -v gdbus >/dev/null 2>&1; then
    gdbus call --session --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus \
        --method org.freedesktop.DBus.ReloadConfig >/dev/null 2>&1 || true
fi

if command -v update-desktop-database >/dev/null 2>&1 && [[ -d "$HOME/.local/share/applications" ]]; then
    update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
fi

# Remove arquivo de IDs dinamicos temporario (o backup original permanece intacto)
rm -f "$BACKUP_ROOT/painel-ids.env"

echo "[4/4] Reabrindo o painel XFCE..."
reabrir_painel

echo "Restauracao concluida com sucesso."
echo "Copia do estado anterior a restauracao salva em: $PRE_BACKUP"
echo "O backup original permanece preservado em: $BACKUP_DIR"
echo "Se as telas de login/inicializacao foram instaladas, desfaca com:"
echo "  sudo bash /var/backups/win11-visual/desfazer-sistema.sh"
echo "Para tirar tambem o chat de IA do Rayforge (se instalado):"
echo "  bash laser/remover-laser.sh"
