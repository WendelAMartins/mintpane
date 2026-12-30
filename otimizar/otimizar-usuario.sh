#!/bin/bash
# Ajustes sem sudo. --desfazer volta ao que era.
# Firefox: nao pedir video AV1 quando o processador nao decodifica AV1 no chip
# (cairia tudo na CPU). O site entrega VP9/H.264, que o chip decodifica.
set -euo pipefail
INI="// inicio win11-otimizar"; FIM="// fim win11-otimizar"
shopt -s nullglob

firefox_aberto() {
    pgrep -u "$(id -u)" -x 'firefox|firefox-bin|firefox-esr' >/dev/null 2>&1
}

tem_av1_hardware() {
    local saida=""
    # Em variavel: "vainfo | grep -q" com pipefail pode falhar ao acaso (SIGPIPE)
    command -v vainfo >/dev/null 2>&1 && saida="$(vainfo 2>/dev/null || true)"
    if grep -qi 'VAProfileAV1' <<< "$saida"; then
        return 0
    fi
    grep -qE 'Intel.*(1[1-9]th Gen|Core\(TM\) Ultra|N[1-3][0-9]{2}\b)|Ryzen [3579] (PRO )?[6-9][0-9]{3}' /proc/cpuinfo
}

if [[ "${1:-}" == "--desfazer" ]] && firefox_aberto; then
    echo "Feche o Firefox e rode de novo." >&2
    exit 1
fi

for perfil in \
    "$HOME"/.mozilla/firefox/*/prefs.js \
    "$HOME"/.var/app/org.mozilla.firefox/.mozilla/firefox/*/prefs.js; do
    u="$(dirname "$perfil")/user.js"
    [[ -f "$u" ]] && sed -i "\#^$INI#,\#^$FIM#d" "$u"
    if [[ "${1:-}" == "--desfazer" ]]; then
        [[ -f "$u" && ! -s "$u" ]] && rm -f "$u"
        # user.js grava em prefs.js; tira so a chave que nos pusemos (Firefox fechado)
        sed -i '/"media.av1.enabled", false/d' "$perfil"
    elif ! tem_av1_hardware; then
        printf '%s\n%s\n%s\n' "$INI" 'user_pref("media.av1.enabled", false);' "$FIM" >> "$u"
    fi
done
echo "Pronto."
