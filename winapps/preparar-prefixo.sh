#!/usr/bin/env bash
# Prepara o prefixo Wine proprio (~/.local/share/win11-programas/prefixo)
# Idempotente: grava versao em ~/.local/share/win11-programas/prefixo-versao
# Nunca usa sudo.

set -euo pipefail

VERSAO="1"
BASE_DIR="${HOME}/.local/share/win11-programas"
PREFIXO="${BASE_DIR}/prefixo"
VERSAO_ARQ="${BASE_DIR}/prefixo-versao"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FONTES_OUT="${BASE_DIR}/fontes"
FORCE=0

if [[ "${1:-}" == "--forcar" ]]; then
    FORCE=1
fi

if ! command -v wine >/dev/null 2>&1; then
    echo "ERRO: Wine nao encontrado." >&2
    echo "Rode: sudo bash winapps/preparar-programas.sh (na pasta do projeto)" >&2
    exit 127
fi

mkdir -p "$BASE_DIR" "$PREFIXO"

# Idempotencia simples por versao
if [[ "$FORCE" -eq 0 && -f "$VERSAO_ARQ" && "$(cat "$VERSAO_ARQ" 2>/dev/null || true)" == "$VERSAO" && -f "$PREFIXO/system.reg" ]]; then
    exit 0
fi

export WINEPREFIX="$PREFIXO"
export WINEARCH="win64"
export WINEDEBUG="-all"

# 1) Criar/atualizar prefixo 64 bits (com suporte a 32 bits no Wine Ubuntu/Mint)
if [[ ! -f "$PREFIXO/system.reg" ]]; then
    WINEDLLOVERRIDES="winemenubuilder.exe=d" DISPLAY="${DISPLAY:-}" wineboot --init
    wineserver -w 2>/dev/null || true
fi

# 2) Isolamento: remover unidade Z: (evita expor todo o sistema de arquivos Linux)
if [[ -L "$PREFIXO/dosdevices/z:" ]]; then
    rm -f "$PREFIXO/dosdevices/z:"
fi

# Remover links simbolicos das pastas do usuario para o HOME, exceto Downloads, Documentos e Area de Trabalho
WIN_USER="${USER:-$(id -un)}"
USER_DIR="$PREFIXO/drive_c/users/$WIN_USER"
if [[ -d "$USER_DIR" ]]; then
    for item in "$USER_DIR"/*; do
        [[ -L "$item" ]] || continue
        nome="$(basename "$item")"
        case "$nome" in
            "Desktop"|"Documents"|"Downloads"|"Área de Trabalho"|"Documentos")
                # Manter ligadas ao perfil do usuario
                ;;
            *)
                rm -f "$item"
                mkdir -p "$item"
                ;;
        esac
    done
fi

# 3) Detectar DPI do XFCE (padrao 96)
DPI=96
if command -v xfconf-query >/dev/null 2>&1; then
    XFCE_DPI="$(xfconf-query -c xsettings -p /Xft/DPI 2>/dev/null || true)"
    if [[ "$XFCE_DPI" =~ ^[0-9]+$ ]] && (( XFCE_DPI >= 72 && XFCE_DPI <= 240 )); then
        DPI="$XFCE_DPI"
    fi
fi
DPI_HEX="$(printf '%08x' "$DPI")"

# 4) Escolher fontes livres com mesmas metricas das fontes do Windows.
#    Noto Sans e mais larga que Arial e corta textos; usar familia Liberation.
#    NAO substituir Tahoma, MS Sans Serif, Microsoft Sans Serif nem MS Shell Dlg (o Wine tem as proprias).
FONTE_SANS="Liberation Sans"
FONTE_SERIF="Liberation Serif"
FONTE_MONO="Liberation Mono"
if command -v fc-list >/dev/null 2>&1; then
    # Em variavel: "fc-list | grep -q" com pipefail falha ao acaso (SIGPIPE)
    FAMILIAS="$(fc-list : family)"
    if ! grep -qx "Liberation Sans" <<< "$FAMILIAS"; then
        if grep -qx "DejaVu Sans" <<< "$FAMILIAS"; then
            FONTE_SANS="DejaVu Sans"
        fi
    fi
    if ! grep -qx "Liberation Serif" <<< "$FAMILIAS"; then
        if grep -qx "DejaVu Serif" <<< "$FAMILIAS"; then
            FONTE_SERIF="DejaVu Serif"
        fi
    fi
    if ! grep -qx "Liberation Mono" <<< "$FAMILIAS"; then
        if grep -qx "DejaVu Sans Mono" <<< "$FAMILIAS"; then
            FONTE_MONO="DejaVu Sans Mono"
        fi
    fi
fi

# 5) Gerar e instalar fontes de simbolos livres (Wingdings, Webdings, Symbol)
WIN_FONTS_DIR="$PREFIXO/drive_c/windows/Fonts"
mkdir -p "$WIN_FONTS_DIR" "$FONTES_OUT"

REG_FONTES=""
if command -v python3 >/dev/null 2>&1 && [[ -f "$SCRIPT_DIR/gerar_fontes_simbolos.py" ]]; then
    if python3 "$SCRIPT_DIR/gerar_fontes_simbolos.py" --out-dir "$FONTES_OUT"; then
        for f in Wingdings.ttf Webdings.ttf Symbol.ttf; do
            if [[ -f "$FONTES_OUT/$f" ]]; then
                cp -f "$FONTES_OUT/$f" "$WIN_FONTS_DIR/$f"
            fi
        done
        REG_FONTES='[HKEY_LOCAL_MACHINE\Software\Microsoft\Windows NT\CurrentVersion\Fonts]
"Wingdings (TrueType)"="Wingdings.ttf"
"Webdings (TrueType)"="Webdings.ttf"
"Symbol (TrueType)"="Symbol.ttf"
'
    else
        echo "AVISO: falha ao gerar fontes de simbolos (verifique se python3-fonttools esta instalado)." >&2
    fi
fi

# 6) Aplicar registro: tema claro, DPI, suavizacao de fonte, FontSubstitutes/Replacements,
#    winemenubuilder ativo SEM associacao de tipos de arquivo.
#    Criar o .reg dentro de drive_c/windows/temp/ para funcionar sem a unidade Z:.
WIN_TMP_DIR="$PREFIXO/drive_c/windows/temp"
mkdir -p "$WIN_TMP_DIR"
TMP_REG="$(mktemp "$WIN_TMP_DIR/win11-prefixo-XXXXXX.reg")"
TMP_REG_WIN="C:\\windows\\temp\\$(basename "$TMP_REG")"
trap 'rm -f "$TMP_REG"' EXIT

cat > "$TMP_REG" <<EOF
Windows Registry Editor Version 5.00

; Desativar associacoes automaticas de tipos de arquivo (.txt, .html, .pdf, etc.)
; mantendo winemenubuilder.exe ativo para atalhos de Menu e Area de Trabalho.
[HKEY_CURRENT_USER\Software\Wine\FileOpenAssociations]
"Enable"="N"

; DPI igual ao do XFCE
[HKEY_CURRENT_USER\Control Panel\Desktop]
"LogPixels"=dword:${DPI_HEX}
"FontSmoothing"="2"
"FontSmoothingType"=dword:00000002
"FontSmoothingGamma"=dword:00000578
"FontSmoothingOrientation"=dword:00000001

[HKEY_LOCAL_MACHINE\System\CurrentControlSet\Hardware Profiles\Current\Software\Fonts]
"LogPixels"=dword:${DPI_HEX}

; Tema claro estilo Windows
[HKEY_CURRENT_USER\Control Panel\Colors]
"ActiveBorder"="224 224 224"
"ActiveTitle"="255 255 255"
"AppWorkSpace"="243 243 243"
"Background"="243 243 243"
"ButtonAlternateFace"="245 245 245"
"ButtonDkShadow"="160 160 160"
"ButtonFace"="243 243 243"
"ButtonHilight"="255 255 255"
"ButtonLight"="235 235 235"
"ButtonShadow"="200 200 200"
"ButtonText"="31 31 31"
"GrayText"="128 128 128"
"Hilight"="0 103 192"
"HilightText"="255 255 255"
"InactiveBorder"="235 235 235"
"InactiveTitle"="243 243 243"
"InactiveTitleText"="95 95 95"
"InfoText"="31 31 31"
"InfoWindow"="255 255 255"
"Menu"="255 255 255"
"MenuBar"="243 243 243"
"MenuHilight"="0 103 192"
"MenuText"="31 31 31"
"Scrollbar"="243 243 243"
"TitleText"="31 31 31"
"Window"="255 255 255"
"WindowFrame"="214 214 214"
"WindowText"="31 31 31"

; Substituicoes de fontes para fontes livres com mesmas metricas
; NAO substituir Tahoma, MS Sans Serif, Microsoft Sans Serif nem MS Shell Dlg
[HKEY_LOCAL_MACHINE\Software\Microsoft\Windows NT\CurrentVersion\FontSubstitutes]
"Segoe UI"="${FONTE_SANS}"
"Arial"="${FONTE_SANS}"
"Helvetica"="${FONTE_SANS}"
"Times New Roman"="${FONTE_SERIF}"
"Courier New"="${FONTE_MONO}"

[HKEY_CURRENT_USER\Software\Wine\Fonts\Replacements]
"Segoe UI"="${FONTE_SANS}"
"Arial"="${FONTE_SANS}"
"Helvetica"="${FONTE_SANS}"
"Times New Roman"="${FONTE_SERIF}"
"Courier New"="${FONTE_MONO}"

${REG_FONTES}
EOF

wine regedit "$TMP_REG_WIN"
wineserver -w 2>/dev/null || true

# 7) Limpar associacoes wine-extension-*.desktop se alguma versao do Wine tiver criado
rm -f "${HOME}/.local/share/applications/wine-extension-"*.desktop 2>/dev/null || true
rm -f "${HOME}/.local/share/mime/packages/x-wine-extension-"*.xml 2>/dev/null || true
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "${HOME}/.local/share/applications" 2>/dev/null || true
fi
if command -v update-mime-database >/dev/null 2>&1; then
    update-mime-database "${HOME}/.local/share/mime" 2>/dev/null || true
fi

# 8) Gravar versao do prefixo
printf '%s\n' "$VERSAO" > "$VERSAO_ARQ"
echo "Prefixo Wine preparado com sucesso (versao ${VERSAO}, fonte: ${FONTE_SANS}, DPI: ${DPI})."
