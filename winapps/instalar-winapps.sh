#!/usr/bin/env bash
# Instala o suporte a programas do Windows para o usuario atual (SEM sudo).
# Copia arquivos para ~/.local/share/win11-programas/app e ~/.local/bin,
# cria o .desktop e associa .exe, .msi, .lnk e .bat (salvando a associacao anterior).

set -euo pipefail

if [[ "${EUID}" -eq 0 ]]; then
    echo "Erro: nao execute instalar-winapps.sh com sudo ou como root." >&2
    exit 1
fi

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE_DIR="${HOME}/.local/share/win11-programas"
APP_DIR="${BASE_DIR}/app"
BIN_DIR="${HOME}/.local/bin"
APPS_DIR="${HOME}/.local/share/applications"
ASSOC_BAK="${BASE_DIR}/associacoes-anteriores.txt"
DESKTOP_ID="win11-abrir-programa.desktop"

mkdir -p "$APP_DIR" "$BIN_DIR" "$APPS_DIR"

# Copiar arquivos de winapps/
for f in \
    win11-abrir-programa \
    preparar-programas.sh \
    preparar-prefixo.sh \
    finalizar.sh \
    gerar_fontes_simbolos.py \
    atalhos.py \
    programas_windows.py \
    FONTES-LICENCA.txt \
    remover-winapps.sh
do
    if [[ -f "$SRC_DIR/$f" ]]; then
        cp -f "$SRC_DIR/$f" "$APP_DIR/$f"
    fi
done

chmod +x "$APP_DIR/win11-abrir-programa" "$APP_DIR/preparar-programas.sh" "$APP_DIR/preparar-prefixo.sh" "$APP_DIR/finalizar.sh" "$APP_DIR/remover-winapps.sh"
ln -sf "$APP_DIR/win11-abrir-programa" "$BIN_DIR/win11-abrir-programa"

# Criar .desktop para abrir programas
cat > "$APPS_DIR/$DESKTOP_ID" <<EOF
[Desktop Entry]
Type=Application
Name=Abrir Programa do Windows
Comment=Executa instaladores e programas (.exe, .msi, .bat, .lnk)
Exec="${BIN_DIR}/win11-abrir-programa" %f
Icon=application-x-ms-dos-executable
Terminal=false
NoDisplay=true
MimeType=application/vnd.microsoft.portable-executable;application/x-msdownload;application/x-ms-dos-executable;application/x-msi;application/x-ms-shortcut;application/x-bat;
EOF

# Salvar associacoes anteriores e aplicar novas (se xdg-mime existir)
MIMES=(
    "application/vnd.microsoft.portable-executable"
    "application/x-msdownload"
    "application/x-ms-dos-executable"
    "application/x-msi"
    "application/x-ms-shortcut"
    "application/x-bat"
)

if command -v xdg-mime >/dev/null 2>&1; then
    if [[ ! -f "$ASSOC_BAK" ]]; then
        : > "$ASSOC_BAK"
        for m in "${MIMES[@]}"; do
            prev="$(xdg-mime query default "$m" 2>/dev/null || true)"
            printf '%s=%s\n' "$m" "$prev" >> "$ASSOC_BAK"
        done
    fi
    for m in "${MIMES[@]}"; do
        xdg-mime default "$DESKTOP_ID" "$m"
    done
fi

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" 2>/dev/null || true
fi

echo "winapps instalado em ${APP_DIR} e ${BIN_DIR}/win11-abrir-programa."
