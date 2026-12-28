#!/bin/bash
# Roda um comando numa tela virtual separada (Xephyr) com gerenciador de janelas proprio
Xephyr :9 -screen 1366x768 -no-host-grab -noreset >/dev/null 2>&1 & X=$!
sleep 1; export DISPLAY=:9 GTK_THEME=$(xfconf-query -c xsettings -p /Net/ThemeName)
xfwm4 --compositor=off >/dev/null 2>&1 & W=$!
trap 'kill -9 $W 2>/dev/null; kill $X 2>/dev/null' EXIT
sleep 1.5; "$@"
