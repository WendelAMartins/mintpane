#!/usr/bin/env bash
# Explorador de Arquivos no arranjo do Windows + tela "Este Computador" com espaco dos discos.
set -euo pipefail

SD="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKUP_ROOT="$HOME/.local/share/win11-backup"
MANIFEST_FILE="$BACKUP_ROOT/manifest.txt"
EC="$HOME/.local/bin/win11-este-computador"
C="THUNAR_COLUMN"

mkdir -p "$BACKUP_ROOT"
touch "$MANIFEST_FILE"

registrar_manifesto() {
    local linha
    for linha in "$@"; do
        [[ -n "$linha" ]] || continue
        if ! grep -qxF "$linha" "$MANIFEST_FILE" 2>/dev/null; then
            printf '%s\n' "$linha" >> "$MANIFEST_FILE"
        fi
    done
}

# Copia arquivo substituindo @HOME@ por $HOME de forma segura (aceita espacos, &, |, \).
copiar_com_home() {
    local src="$1"
    local dst="$2"
    python3 - "$src" "$dst" <<'PYEOF'
import os
import sys

src, dst = sys.argv[1], sys.argv[2]
home = os.environ.get("HOME", "")
with open(src, "r", encoding="utf-8") as fh:
    content = fh.read()
content = content.replace("@HOME@", home)
os.makedirs(os.path.dirname(dst), exist_ok=True)
with open(dst, "w", encoding="utf-8") as fh:
    fh.write(content)
PYEOF
}

xs(){ xfconf-query -c thunar -p "$1" -n -t "$2" -s "$3"; }

xs /last-view string ThunarDetailsView
xs /default-view string ThunarDetailsView
xs /last-details-view-column-order string "${C}_NAME,${C}_DATE_MODIFIED,${C}_TYPE,${C}_SIZE,${C}_SIZE_IN_BYTES,${C}_DATE_ACCESSED,${C}_DATE_CREATED,${C}_OWNER,${C}_PERMISSIONS,${C}_MIME_TYPE,${C}_GROUP,${C}_DATE_DELETED,${C}_RECENCY,${C}_LOCATION"
xs /last-details-view-visible-columns string "${C}_NAME,${C}_DATE_MODIFIED,${C}_TYPE,${C}_SIZE"
xs /last-details-view-zoom-level string THUNAR_ZOOM_LEVEL_50_PERCENT
xs /last-location-bar string ThunarLocationButtons
xs /misc-date-style string THUNAR_DATE_STYLE_CUSTOM
xs /misc-date-custom-style string "%d/%m/%Y %H:%M"
xs /last-window-width int 1000
xs /last-window-height int 620
xs /last-separator-position int 200

# "Computador" do Thunar nao mostra espaco livre: usa-se a nossa tela no lugar
xfconf-query -c thunar -p /hidden-bookmarks -n -a -t string -s "computer:///" -t string -s "recent:///" -t string -s "file:///"

# Menu do botao direito com os nomes do Windows (com @HOME@ substituido)
U="$HOME/.config/Thunar/uca.xml"
if [[ -f "$SD/uca.xml" ]]; then
    mkdir -p "$HOME/.config/Thunar"
    TMP_UCA="$(mktemp)"
    copiar_com_home "$SD/uca.xml" "$TMP_UCA"
    if [[ ! -f "$U" ]] || ! cmp -s "$TMP_UCA" "$U"; then
        mv "$TMP_UCA" "$U"
        registrar_manifesto ".config/Thunar/uca.xml"
    else
        rm -f "$TMP_UCA"
    fi
fi

# Icones de disco (backup original ja feito pelo instalar.sh em win11-backup/original)
I="$HOME/.local/share/icons/Win11/devices/scalable"
if [[ -d "$I" && -d "$SD/icones-disco" ]]; then
    for f in "$SD/icones-disco/"*.svg; do
        [[ -f "$f" ]] || continue
        n="$(basename "$f")"
        cp -a "$f" "$I/$n"
        registrar_manifesto ".local/share/icons/Win11/devices/scalable/$n"
    done
fi

# Oculta apenas pastas padrao nao usadas na pasta pessoal (Ctrl+H mostra); nada e movido nem apagado
for tipo_xdg in TEMPLATES PUBLICSHARE; do
    pasta_xdg="$(xdg-user-dir "$tipo_xdg" 2>/dev/null || true)"
    if [[ -n "$pasta_xdg" && "$pasta_xdg" != "$HOME" && "$pasta_xdg" == "$HOME/"* ]]; then
        n="$(basename "$pasta_xdg")"
        grep -qxF "$n" "$HOME/.hidden" 2>/dev/null || printf '%s\n' "$n" >> "$HOME/.hidden"
    fi
done

# Area de Trabalho e Windows+E abrem "Este Computador" (lancador da barra e gerenciado apenas por barra.sh)
xfconf-query -c xfce4-keyboard-shortcuts -p "/commands/custom/<Super>e" -n -t string -s "$EC"

DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || printf '%s' "$HOME/Desktop")"
A="$DESKTOP_DIR/Este Computador.desktop"
if [[ -f "$A" ]]; then
    python3 - "$A" "$EC" <<'PYEOF'
import re
import sys

path, ec_cmd = sys.argv[1:3]
with open(path, "r", encoding="utf-8") as fh:
    content = fh.read()
new_content = re.sub(
    r"^Exec=thunar computer:///$",
    f"Exec={ec_cmd}",
    content,
    flags=re.MULTILINE,
)
if new_content != content:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(new_content)
PYEOF
fi

# Explorador proprio (o Thunar continua instalado como reserva: comando "thunar")
L="$HOME/.local/share/win11-explorer"
EX="$HOME/.local/bin/win11-explorer"
mkdir -p "$L" "$HOME/.local/bin" "$HOME/.local/share/dbus-1/services" "$HOME/.local/share/xfce4/helpers" "$HOME/.config/xfce4"

if [[ -d "$SD/explorer-lib" ]]; then
    cp -a "$SD/explorer-lib/"*.py "$L/"
    registrar_manifesto ".local/share/win11-explorer"
fi

for b in win11-explorer win11-este-computador; do
    if [[ -f "$SD/bin/$b" ]]; then
        cp -a "$SD/bin/$b" "$HOME/.local/bin/$b"
        chmod +x "$HOME/.local/bin/$b"
        registrar_manifesto ".local/bin/$b"
    fi
done

# Area de Trabalho, Lixeira e "mostrar na pasta" do navegador abrem no nosso Explorador
for n in org.xfce.FileManager org.freedesktop.FileManager1; do
    printf '[D-BUS Service]\nName=%s\nExec=%s --servico\n' "$n" "$EX" > "$HOME/.local/share/dbus-1/services/$n.service"
    registrar_manifesto ".local/share/dbus-1/services/$n.service"
done

# Thunar so quando algum pedido e repassado a ele; sem --daemon, sai sozinho depois
printf '[D-BUS Service]\nName=org.xfce.Thunar\nExec=/usr/bin/Thunar --gapplication-service\n' > "$HOME/.local/share/dbus-1/services/org.xfce.Thunar.service"
registrar_manifesto ".local/share/dbus-1/services/org.xfce.Thunar.service"

# No login, o nosso servico entra no lugar do "Thunar --daemon"
for i in 0 1 2 3 4 5 6 7; do
    p="/sessions/Failsafe/Client${i}_Command"
    if xfconf-query -c xfce4-session -p "$p" 2>/dev/null | grep -x 'Thunar' >/dev/null; then
        xfconf-query -c xfce4-session -p "$p" -n -a -t string -s "$EX" -t string -s "--servico"
    fi
done

gdbus call --session --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus \
    --method org.freedesktop.DBus.ReloadConfig >/dev/null 2>&1 || true

# Gerenciador de arquivos preferido do XFCE (pendrive que abre sozinho etc.)
printf '%s\n' \
    '[Desktop Entry]' \
    'Version=1.0' \
    'Type=X-XFCE-Helper' \
    'Name=Explorador de Arquivos' \
    'Icon=system-file-manager' \
    'StartupNotify=true' \
    'X-XFCE-Binaries=win11-explorer;' \
    'X-XFCE-Category=FileManager' \
    "X-XFCE-Commands=$EX;" \
    "X-XFCE-CommandsWithParameter=$EX \"%s\";" \
    > "$HOME/.local/share/xfce4/helpers/win11-explorer.desktop"
registrar_manifesto ".local/share/xfce4/helpers/win11-explorer.desktop"

H="$HOME/.config/xfce4/helpers.rc"
if grep -q '^FileManager=' "$H" 2>/dev/null; then
    sed -i 's/^FileManager=.*/FileManager=win11-explorer/' "$H"
else
    printf 'FileManager=win11-explorer\n' >> "$H"
fi

# Solta os nomes que o Thunar em segundo plano estiver segurando (so se nao tiver janela aberta)
if ! wmctrl -lx 2>/dev/null | grep -i 'thunar\.thunar' >/dev/null; then
    thunar -q >/dev/null 2>&1 || true
fi

# Reinicia o servico com a versao nova (so se nao houver janela do Explorador aberta)
if ! wmctrl -lx 2>/dev/null | grep -i 'win11-explorer' >/dev/null; then
    pkill -u "$(id -u)" -f "$EX( |\$)" 2>/dev/null || true
    sleep 1
    setsid "$EX" --servico >/dev/null 2>&1 &
fi

exit 0
