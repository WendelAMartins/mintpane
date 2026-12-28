#!/usr/bin/env bash
# Area de Trabalho: atalhos conhecidos abrem sem aviso e nomes legiveis em qualquer papel de parede.
set -euo pipefail

D="$(xdg-user-dir DESKTOP 2>/dev/null || printf '%s' "$HOME/Desktop")"

confiar() { # arquivo, Exec esperado: so marca se o atalho faz exatamente o que deveria
    local arq="$1"
    local esperado="$2"
    [[ -f "$arq" ]] || return 0
    [[ "$(grep -m1 '^Exec=' "$arq" || true)" == "Exec=$esperado" ]] || {
        echo "Aviso: $arq mudou; nao marcado como confiavel." >&2
        return 0
    }
    chmod u+x "$arq"
    if command -v gio >/dev/null 2>&1; then
        gio set -t string "$arq" metadata::xfce-exe-checksum "$(sha256sum "$arq" | cut -d' ' -f1)" || \
            echo "Aviso: nao foi possivel marcar $arq como confiavel." >&2
    fi
}

confiar "$D/Este Computador.desktop" "$HOME/.local/bin/win11-este-computador"
confiar "$D/Google Chrome.desktop" "/usr/bin/google-chrome-stable %U"
confiar "$D/Painel de Controle.desktop" "$HOME/.local/bin/win11-settings"
confiar "$D/Programas e Recursos.desktop" "$HOME/.local/bin/win11-programs-features"

if command -v xfconf-query >/dev/null 2>&1; then
    xfconf-query -c xfce4-desktop -p /desktop-icons/font-size -n -t double -s 10
fi

# Reabre a area de trabalho para reler o estilo
if command -v xfdesktop >/dev/null 2>&1; then
    xfdesktop --quit >/dev/null 2>&1 || true
    for _ in $(seq 20); do
        pgrep -x xfdesktop >/dev/null || break
        sleep 0.2
    done
    env PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin:/usr/games" setsid xfdesktop >/dev/null 2>&1 &
fi
