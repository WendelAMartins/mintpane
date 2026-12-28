#!/usr/bin/env bash
# Chat de IA do Rayforge: instala ou atualiza (sem sudo). Desfaz com remover-laser.sh
set -euo pipefail

SD="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="org.rayforge.rayforge"
CFG="$HOME/.var/app/$APP/config/rayforge"
SRV="$HOME/.local/share/dbus-1/services"

if pgrep -f '/app/bin/rayforge' >/dev/null 2>&1; then
    echo "Feche o Rayforge antes de instalar." >&2
    exit 1
fi

mkdir -p "$CFG/addons" "$SRV" "$HOME/.local/bin"

if [[ -n "$CFG" && -d "$CFG/addons/laser_ia" ]]; then
    rm -rf "$CFG/addons/laser_ia"
fi
cp -a "$SD/addon" "$CFG/addons/laser_ia"

pkill -u "$USER" -f "$HOME/.local/bin/win11-laser-ia" 2>/dev/null || true
install -m 755 "$SD/win11-laser-ia" "$HOME/.local/bin/win11-laser-ia"
printf '[D-BUS Service]\nName=br.win11.LaserIA\nExec=%s\n' "$HOME/.local/bin/win11-laser-ia" > "$SRV/br.win11.LaserIA.service"

# O Rayforge continua isolado: so ganha permissao para falar com esta ponte
flatpak override --user --talk-name=br.win11.LaserIA --env=GSK_RENDERER=cairo "$APP"
gdbus call --session --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus \
    --method org.freedesktop.DBus.ReloadConfig >/dev/null

# Atalho na Area de Trabalho, como no Windows
DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || printf '%s' "$HOME/Desktop")"
ATALHO="$DESKTOP_DIR/Rayforge (Otimizado).desktop"
ORIGEM="$HOME/.local/share/flatpak/exports/share/applications/$APP.desktop"
[[ -e "$ORIGEM" ]] || ORIGEM="/var/lib/flatpak/exports/share/applications/$APP.desktop"
if [[ -f "$ORIGEM" ]]; then
    cp "$ORIGEM" "$ATALHO"
    sed -i -e 's/^Name=.*/Name=Rayforge (Otimizado)/' -e '/^Name\[/d' "$ATALHO"
    chmod +x "$ATALHO"
    if command -v gio >/dev/null 2>&1; then
        gio set -t string "$ATALHO" metadata::xfce-exe-checksum "$(sha256sum "$ATALHO" | cut -d' ' -f1)" || true
    fi
fi

echo "Chat do Rayforge instalado."
