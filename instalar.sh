#!/usr/bin/env bash
set -euo pipefail

# Instalador publico do pacote "Mint com jeito de Windows" (Linux Mint 22 XFCE).
# Roda SOMENTE dentro de ~ (sem sudo) e e idempotente.
#
# Uso: ./instalar.sh [--sim] [--teste] [--com-laser] [--com-winapps] [--sem-menu]

ASSUMIR_SIM=0
MODO_TESTE=0
COM_LASER=0
COM_WINAPPS=0
SEM_MENU=0

for arg in "$@"; do
    case "$arg" in
        --sim)
            ASSUMIR_SIM=1
            ;;
        --teste)
            MODO_TESTE=1
            ;;
        --com-laser)
            COM_LASER=1
            ;;
        --com-winapps)
            COM_WINAPPS=1
            ;;
        --sem-menu)
            SEM_MENU=1
            ;;
        -h|--help)
            cat <<'EOF'
Uso: ./instalar.sh [opcoes]

Opcoes:
  --sim           Pula a pergunta de confirmacao.
  --teste         So verifica o ambiente e mostra o que mudaria (nao altera nada).
  --com-laser     Instala tambem o modulo opcional do chat de IA do Rayforge (se existir).
  --com-winapps   Instala tambem o modulo opcional de programas Windows (se existir).
  --sem-menu      Nao troca o menu do painel nem os atalhos Super_L/<Super>s.
  -h, --help      Mostra esta ajuda.

Backup original (criado apenas na primeira vez, nunca sobrescrito):
  ~/.local/share/win11-backup/original
EOF
            exit 0
            ;;
        *)
            echo "Opcao desconhecida: $arg" >&2
            echo "Use ./instalar.sh --help para ver as opcoes." >&2
            exit 1
            ;;
    esac
done

if [[ "${EUID}" -eq 0 ]]; then
    echo "Erro: nao execute este instalador com sudo ou como root." >&2
    echo "Ele altera apenas arquivos dentro da sua pasta pessoal (~)." >&2
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKUP_ROOT="$HOME/.local/share/win11-backup"
BACKUP_DIR="$BACKUP_ROOT/original"
ESTADO_FILE="$BACKUP_DIR/estado.txt"
MANIFEST_FILE="$BACKUP_ROOT/manifest.txt"
DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || printf '%s' "$HOME/Desktop")"

XFCONF_CANAIS=(
    pointers
    xsettings
    xfwm4
    thunar
    xfce4-desktop
    xfce4-keyboard-shortcuts
    xfce4-terminal
    xfce4-panel
    xfce4-session
)

DBUS_SERVICOS=(
    "org.xfce.FileManager.service"
    "org.freedesktop.FileManager1.service"
    "org.xfce.Thunar.service"
)

# --- 1. Verificacao de XFCE 4.18+ e dependencias ---
ERROS=0
FALTANDO_APT=()

verificar_xfce() {
    local versao=""
    local cmd=""
    for c in xfce4-panel xfce4-session xfce4-about; do
        if command -v "$c" >/dev/null 2>&1; then
            cmd="$c"
            break
        fi
    done

    if [[ -z "$cmd" ]]; then
        echo "  [FALHOU] XFCE nao encontrado (xfce4-panel/xfce4-session/xfce4-about ausentes)." >&2
        ERROS=1
        return
    fi

    versao="$("$cmd" --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+' | head -n1 || true)"
    if [[ -z "$versao" ]]; then
        echo "  [FALHOU] Nao foi possivel identificar a versao do XFCE via $cmd." >&2
        ERROS=1
        return
    fi

    local major="${versao%%.*}"
    local minor="${versao#*.}"
    if (( major > 4 || (major == 4 && minor >= 18) )); then
        echo "  [OK] XFCE $versao (exigido: 4.18+)."
    else
        echo "  [FALHOU] XFCE $versao encontrado; este pacote exige XFCE 4.18 ou superior." >&2
        ERROS=1
    fi
}

verificar_dependencias() {
    if command -v python3 >/dev/null 2>&1 && python3 -c "import gi" >/dev/null 2>&1; then
        echo "  [OK] python3-gi"
    else
        echo "  [FALHOU] python3-gi ausente" >&2
        FALTANDO_APT+=("python3-gi")
        ERROS=1
    fi

    if command -v python3 >/dev/null 2>&1 && python3 -c "import gi; gi.require_version('Gtk', '3.0'); from gi.repository import Gtk" >/dev/null 2>&1; then
        echo "  [OK] gir1.2-gtk-3.0"
    else
        echo "  [FALHOU] gir1.2-gtk-3.0 ausente" >&2
        FALTANDO_APT+=("gir1.2-gtk-3.0")
        ERROS=1
    fi

    if command -v xfconf-query >/dev/null 2>&1; then
        echo "  [OK] xfconf-query"
    else
        echo "  [FALHOU] xfconf-query ausente" >&2
        FALTANDO_APT+=("xfce4-settings")
        ERROS=1
    fi

    if command -v wmctrl >/dev/null 2>&1; then
        echo "  [OK] wmctrl"
    else
        echo "  [FALHOU] wmctrl ausente" >&2
        FALTANDO_APT+=("wmctrl")
        ERROS=1
    fi
}

echo "Verificando ambiente e dependencias..."
verificar_xfce
verificar_dependencias

if [[ "$ERROS" -ne 0 && "$MODO_TESTE" -eq 0 ]]; then
    echo "" >&2
    echo "Corrija os itens acima antes de instalar." >&2
    if [[ "${#FALTANDO_APT[@]}" -gt 0 ]]; then
        echo "Para instalar as dependencias no Linux Mint / Ubuntu:" >&2
        echo "  sudo apt install ${FALTANDO_APT[*]}" >&2
    fi
    exit 1
fi

echo ""
echo "O que sera alterado (apenas em $HOME, sem sudo):"
echo "  - Backup original: $BACKUP_DIR"
if [[ -f "$BACKUP_DIR/completo" ]]; then
    echo "    (ja existe e sera preservado sem sobrescrever)"
else
    echo "    (sera criado agora antes de qualquer mudanca)"
fi
echo "  - Tema GTK: ~/.themes/Win11-Light e ~/.config/gtk-3.0/gtk.css"
echo "  - Icones (se presentes no pacote): ~/.local/share/icons"
echo "  - Aplicativos e scripts: ~/.local/bin/win11-*, ~/.local/share/win11-{settings,start,explorer,sistema}"
echo "  - Atalhos .desktop: ~/.local/share/applications/ (com @HOME@ substituido por $HOME)"
echo "  - Terminal: ~/.config/xfce4/terminal/terminalrc e canal xfconf xfce4-terminal"
echo "  - Configuracoes XFCE (xfconf): xsettings, xfwm4, thunar, xfce4-desktop, xfce4-keyboard-shortcuts, xfce4-panel, xfce4-session, pointers"
echo "  - Painel XFCE: descobre IDs existentes ou monta painel completo novo (sem supor numeros fixos)"
echo "  - Thunar / Explorador: ~/.config/Thunar/uca.xml, ~/.config/xfce4/helpers.rc e servicos D-Bus em ~/.local/share/dbus-1/services/"
echo "  - Area de trabalho: confianca nos atalhos conhecidos e tamanho da fonte"
if [[ "$SEM_MENU" -eq 1 ]]; then
    echo "  - Opcao --sem-menu: mantem o menu atual do painel e atalhos Super_L/<Super>s"
fi
if [[ "$COM_LASER" -eq 1 ]]; then
    if [[ -f "$SCRIPT_DIR/laser/instalar-laser.sh" ]]; then
        echo "  - Modulo opcional --com-laser: executa laser/instalar-laser.sh"
    else
        echo "  - Modulo opcional --com-laser: laser/instalar-laser.sh nao encontrado (sera ignorado)"
    fi
fi
if [[ "$COM_WINAPPS" -eq 1 ]]; then
    if [[ -f "$SCRIPT_DIR/winapps/instalar-winapps.sh" ]]; then
        echo "  - Modulo opcional --com-winapps: executa winapps/instalar-winapps.sh"
    else
        echo "  - Modulo opcional --com-winapps: winapps/instalar-winapps.sh nao encontrado (sera ignorado)"
    fi
fi

if [[ "$MODO_TESTE" -eq 1 ]]; then
    echo ""
    if [[ "$ERROS" -ne 0 ]]; then
        echo "Modo --teste finalizado com pendencias de ambiente."
        if [[ "${#FALTANDO_APT[@]}" -gt 0 ]]; then
            echo "Sugestao: sudo apt install ${FALTANDO_APT[*]}"
        fi
        exit 1
    fi
    echo "Modo --teste: nenhuma alteracao foi feita."
    exit 0
fi

if [[ "$ASSUMIR_SIM" -eq 0 ]]; then
    echo ""
    read -r -p "Deseja continuar com a instalacao? [s/N]: " RESP
    case "${RESP:-N}" in
        s|S|sim|SIM)
            ;;
        *)
            echo "Instalacao cancelada. Nada foi alterado."
            exit 0
            ;;
    esac
fi

# --- 2. Backup original completo (somente na primeira vez, nunca sobrescreve) ---
salvar_item_backup() {
    local rel="$1"
    local abs="$HOME/$rel"
    local dst="$BACKUP_DIR/files/$rel"

    if [[ -e "$abs" || -L "$abs" ]]; then
        mkdir -p "$(dirname "$dst")"
        cp -a "$abs" "$dst"
        printf 'EXISTS:%s\n' "$rel" >> "$ESTADO_FILE"
    else
        printf 'ABSENT:%s\n' "$rel" >> "$ESTADO_FILE"
    fi
}

salvar_caminho_absoluto_backup() {
    local abs="$1"
    local key="$2"
    local dst="$BACKUP_DIR/extra/$key"

    if [[ -e "$abs" || -L "$abs" ]]; then
        mkdir -p "$(dirname "$dst")"
        cp -a "$abs" "$dst"
        printf 'EXTRA_EXISTS:%s:%s\n' "$key" "$abs" >> "$ESTADO_FILE"
    else
        printf 'EXTRA_ABSENT:%s:%s\n' "$key" "$abs" >> "$ESTADO_FILE"
    fi
}

fazer_backup_original() {
    mkdir -p "$BACKUP_ROOT"

    if [[ -f "$BACKUP_DIR/completo" ]]; then
        echo "Backup original ja existe em $BACKUP_DIR (preservado sem sobrescrever)."
        return 0
    fi

    # Se existir pasta incompleta (interrupcao anterior), recria do zero
    if [[ -d "$BACKUP_DIR" ]]; then
        echo "Backup original incompleto encontrado; recriando: $BACKUP_DIR"
        case "$BACKUP_DIR" in
            "$HOME/.local/share/win11-backup/original")
                rm -rf "$BACKUP_DIR"
                ;;
            *)
                echo "Erro de seguranca: caminho de backup inesperado: $BACKUP_DIR" >&2
                exit 1
                ;;
        esac
    fi

    echo "Criando backup original em $BACKUP_DIR ..."
    mkdir -p "$BACKUP_DIR/files" "$BACKUP_DIR/extra"
    : > "$ESTADO_FILE"

    # O xfconfd grava em disco com alguns segundos de atraso
    sleep 6
    mkdir -p "$BACKUP_DIR/xfconf-lista"

    # Canais xfconf usados
    for ch in "${XFCONF_CANAIS[@]}"; do
        xfconf-query -c "$ch" -l > "$BACKUP_DIR/xfconf-lista/$ch.txt" 2>/dev/null || true
        salvar_item_backup ".config/xfce4/xfconf/xfce-perchannel-xml/${ch}.xml"
    done

    # Painel completo (inclui todos os launcher-* existentes)
    salvar_item_backup ".config/xfce4/panel"

    # Thunar uca.xml e helpers.rc
    salvar_item_backup ".config/Thunar/uca.xml"
    salvar_item_backup ".config/xfce4/helpers.rc"

    # Servicos D-Bus e helper do explorador
    for srv in "${DBUS_SERVICOS[@]}"; do
        salvar_item_backup ".local/share/dbus-1/services/$srv"
    done
    if [[ "$COM_LASER" -eq 1 ]]; then
        salvar_item_backup ".local/share/dbus-1/services/br.win11.LaserIA.service"
    fi
    salvar_item_backup ".local/share/xfce4/helpers/win11-explorer.desktop"

    # GTK CSS, terminal, tema, .hidden
    salvar_item_backup ".config/gtk-3.0/gtk.css"
    salvar_item_backup ".config/xfce4/terminal/terminalrc"
    salvar_item_backup ".themes/Win11-Light"
    salvar_item_backup ".hidden"

    # Pastas win11-* e binarios win11-*
    salvar_item_backup ".local/share/win11-settings"
    salvar_item_backup ".local/share/win11-start"
    salvar_item_backup ".local/share/win11-explorer"
    salvar_item_backup ".local/share/win11-sistema"
    if [[ -d "$HOME/.local/bin" ]]; then
        for f in "$HOME/.local/bin"/win11-*; do
            [[ -e "$f" || -L "$f" ]] || continue
            salvar_item_backup ".local/bin/$(basename "$f")"
        done
    fi

    # Arquivos .desktop que podem ser criados/alterados
    if [[ -d "$SCRIPT_DIR/applications" ]]; then
        for f in "$SCRIPT_DIR/applications/"*.desktop; do
            [[ -f "$f" ]] || continue
            local base
            base="$(basename "$f")"
            case "$base" in
                com.anthropic.Claude.desktop|webapp-OnlineChat4519.desktop)
                    continue
                    ;;
            esac
            salvar_item_backup ".local/share/applications/$base"
        done
    fi

    # Icones que podem ser criados/alterados
    salvar_item_backup ".local/share/icons/win11-start.svg"
    if [[ -d "$SCRIPT_DIR/icones-disco" ]]; then
        for f in "$SCRIPT_DIR/icones-disco/"*.svg; do
            [[ -f "$f" ]] || continue
            salvar_item_backup ".local/share/icons/Win11/devices/scalable/$(basename "$f")"
        done
    fi

    # Atalho Este Computador na Area de Trabalho (se existir)
    if [[ -n "$DESKTOP_DIR" ]]; then
        salvar_caminho_absoluto_backup "$DESKTOP_DIR/Este Computador.desktop" "desktop/Este Computador.desktop"
    fi

    # Copia completa do diretorio applications se existir (protecao extra)
    if [[ -d "$HOME/.local/share/applications" ]]; then
        mkdir -p "$BACKUP_DIR/extra"
        cp -a "$HOME/.local/share/applications" "$BACKUP_DIR/extra/applications-snapshot"
    fi

    # Marca backup como completo ANTES de qualquer alteracao
    printf '%s\n' "$(date -Iseconds)" > "$BACKUP_DIR/completo"
    echo "Backup original concluido com seguranca."
}

registrar_manifesto() {
    touch "$MANIFEST_FILE"
    local linha
    for linha in "$@"; do
        [[ -n "$linha" ]] || continue
        if ! grep -qxF "$linha" "$MANIFEST_FILE" 2>/dev/null; then
            printf '%s\n' "$linha" >> "$MANIFEST_FILE"
        fi
    done
}

fazer_backup_original
touch "$MANIFEST_FILE"

# --- 3. Executar etapas existentes ---
echo ""
echo "Executando aplicacao principal..."
APLICAR_ARGS=()
if [[ "$SEM_MENU" -eq 1 ]]; then
    APLICAR_ARGS+=("--sem-menu")
fi
bash "$SCRIPT_DIR/aplicar.sh" "${APLICAR_ARGS[@]}"

# --- 4. Modulos opcionais ---
if [[ "$COM_LASER" -eq 1 ]]; then
    if [[ -f "$SCRIPT_DIR/laser/instalar-laser.sh" ]]; then
        echo ""
        echo "Instalando modulo opcional: laser (chat de IA do Rayforge)..."
        bash "$SCRIPT_DIR/laser/instalar-laser.sh"
        registrar_manifesto \
            ".local/bin/win11-laser-ia" \
            ".local/share/dbus-1/services/br.win11.LaserIA.service"
    else
        echo ""
        echo "Aviso: --com-laser solicitado, mas $SCRIPT_DIR/laser/instalar-laser.sh nao existe."
    fi
fi

if [[ "$COM_WINAPPS" -eq 1 ]]; then
    if [[ -f "$SCRIPT_DIR/winapps/instalar-winapps.sh" ]]; then
        echo ""
        echo "Instalando modulo opcional: winapps..."
        bash "$SCRIPT_DIR/winapps/instalar-winapps.sh"
    else
        echo ""
        echo "Aviso: --com-winapps solicitado, mas $SCRIPT_DIR/winapps/instalar-winapps.sh ainda nao existe."
    fi
fi

echo ""
echo "Instalacao concluida!"
echo "Para voltar exatamente ao estado anterior: ./restaurar.sh"
