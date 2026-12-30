#!/usr/bin/env bash
# Remove o winapps do usuario atual (SEM sudo), restaurando associacoes anteriores.
# NAO apaga ~/.local/share/win11-programas/prefixo sem perguntar.

set -euo pipefail

if [[ "${EUID}" -eq 0 ]]; then
    echo "Erro: nao execute remover-winapps.sh com sudo ou como root." >&2
    exit 1
fi

BASE_DIR="${HOME}/.local/share/win11-programas"
APP_DIR="${BASE_DIR}/app"
PREFIXO="${BASE_DIR}/prefixo"
BIN_LINK="${HOME}/.local/bin/win11-abrir-programa"
APPS_DIR="${HOME}/.local/share/applications"
DESKTOP_FILE="${APPS_DIR}/win11-abrir-programa.desktop"
ASSOC_BAK="${BASE_DIR}/associacoes-anteriores.txt"

# Restaurar associacoes anteriores (e apagar nossa associacao quando nao havia anterior)
MIMEAPPS="${XDG_CONFIG_HOME:-$HOME/.config}/mimeapps.list"
if [[ -f "$ASSOC_BAK" ]]; then
    while IFS='=' read -r mime prev; do
        [[ -n "$mime" ]] || continue
        if [[ -n "$prev" ]]; then
            if command -v xdg-mime >/dev/null 2>&1; then
                xdg-mime default "$prev" "$mime" 2>/dev/null || true
            fi
        elif [[ -f "$MIMEAPPS" ]] && command -v python3 >/dev/null 2>&1; then
            python3 - "$MIMEAPPS" "$mime" "win11-abrir-programa.desktop" <<'PYEOF'
import sys

path, mime, target = sys.argv[1], sys.argv[2], sys.argv[3]
try:
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        lines = f.readlines()
except OSError:
    raise SystemExit(0)

out = []
prefix = mime + "="
for line in lines:
    stripped = line.strip()
    if stripped.startswith(prefix):
        val = stripped[len(prefix):]
        items = [x for x in val.split(";") if x and x != target]
        if items:
            suffix = ";" if val.endswith(";") else ""
            out.append(f"{mime}={';'.join(items)}{suffix}\n")
        continue
    out.append(line)

with open(path, "w", encoding="utf-8") as f:
    f.writelines(out)
PYEOF
        fi
    done < "$ASSOC_BAK"
    rm -f "$ASSOC_BAK"
fi

rm -f "$BIN_LINK" "$DESKTOP_FILE"
rm -rf "$APP_DIR"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" 2>/dev/null || true
fi

# Perguntar antes de apagar o prefixo com programas do usuario
if [[ -d "$PREFIXO" ]]; then
    apagar="n"
    if [[ -t 0 ]]; then
        read -r -p "Deseja apagar tambem os programas do Windows instalados em ${PREFIXO}? [s/N] " resp
        apagar="${resp,,}"
    elif command -v zenity >/dev/null 2>&1; then
        if zenity --question --title="Remover programas do Windows?" \
            --text="Deseja apagar também os programas do Windows instalados em:\n${PREFIXO}?" \
            --default-cancel 2>/dev/null; then
            apagar="s"
        fi
    fi
    if [[ "$apagar" == "s" || "$apagar" == "sim" || "$apagar" == "y" || "$apagar" == "yes" ]]; then
        if [[ -f "${BASE_DIR}/atalhos-gerenciados.txt" ]]; then
            while IFS= read -r desk; do
                [[ -n "$desk" && "$desk" == *.desktop && "$desk" == "$HOME/"* && "$desk" != *"/../"* && "$desk" != *"/.." && -f "$desk" && ! -L "$desk" ]] || continue
                rm -f "$desk" 2>/dev/null || true
            done < "${BASE_DIR}/atalhos-gerenciados.txt"
        fi
        rm -rf "$PREFIXO" "${BASE_DIR}/prefixo-versao" "${BASE_DIR}/fontes" "${BASE_DIR}/icones" "${BASE_DIR}/atalhos-gerenciados.txt"
        echo "Prefixo removido."
    else
        echo "Prefixo mantido em: ${PREFIXO}"
    fi
fi

echo "winapps removido."
