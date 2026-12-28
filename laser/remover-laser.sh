#!/usr/bin/env bash
# Remove so o chat; o Rayforge, os projetos e as configuracoes da maquina ficam
set -euo pipefail

APP="org.rayforge.rayforge"
CFG="$HOME/.var/app/$APP/config/rayforge"
DATA="$HOME/.var/app/$APP/data"

pkill -u "$USER" -f "$HOME/.local/bin/win11-laser-ia" 2>/dev/null || true

if [[ -n "$CFG" && -d "$CFG/addons/laser_ia" ]]; then
    rm -rf "$CFG/addons/laser_ia"
fi
if [[ -n "$DATA" && -d "$DATA/ia-chat" ]]; then
    rm -rf "$DATA/ia-chat"
fi
if [[ -d "$HOME/.local/share/win11-laser-ia" ]]; then
    rm -rf "$HOME/.local/share/win11-laser-ia"  # login do Claude feito so para o chat
fi
rm -f "$HOME/.local/bin/win11-laser-ia" "$HOME/.local/share/dbus-1/services/br.win11.LaserIA.service"

if command -v flatpak >/dev/null 2>&1; then
    flatpak override --user --no-talk-name=br.win11.LaserIA "$APP" || true
fi
if command -v gdbus >/dev/null 2>&1; then
    gdbus call --session --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus \
        --method org.freedesktop.DBus.ReloadConfig >/dev/null || true
fi

echo "Chat removido."
