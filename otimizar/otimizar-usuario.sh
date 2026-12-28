#!/bin/bash
# Ajustes sem sudo. --desfazer volta ao que era.
# Firefox: nao pedir video AV1 quando o processador nao decodifica AV1 no chip
# (cairia tudo na CPU). O site entrega VP9/H.264, que o chip decodifica.
set -euo pipefail
INI="// inicio win11-otimizar"; FIM="// fim win11-otimizar"
shopt -s nullglob
for perfil in "$HOME"/.mozilla/firefox/*/prefs.js; do
    u="$(dirname "$perfil")/user.js"
    [[ -f "$u" ]] && sed -i "\#^$INI#,\#^$FIM#d" "$u"
    if [[ "${1:-}" == "--desfazer" ]]; then
        [[ -f "$u" && ! -s "$u" ]] && rm -f "$u"
        # user.js grava em prefs.js; tira so a chave que nos pusemos (Firefox fechado)
        if pgrep -u "$(id -u)" -x 'firefox|firefox-bin' >/dev/null; then echo "Feche o Firefox e rode de novo."; exit 1; fi
        sed -i '/"media.av1.enabled", false/d' "$perfil"
    elif ! grep -qE 'Intel.*(1[1-9]th Gen|Core\(TM\) Ultra|N[1-3][0-9]{2}\b)|Ryzen [3579] (PRO )?[6-9][0-9]{3}' /proc/cpuinfo; then
        printf '%s\n%s\n%s\n' "$INI" 'user_pref("media.av1.enabled", false);' "$FIM" >> "$u"
    fi
done
echo "Pronto."
