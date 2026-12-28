#!/usr/bin/env bash
set -euo pipefail

# Aplica o pacote visual Win11 no XFCE apenas dentro de ~ (sem sudo, idempotente).
# Uso: ./aplicar.sh [--sem-menu]

SEM_MENU=0
for arg in "$@"; do
    case "$arg" in
        --sem-menu)
            SEM_MENU=1
            ;;
        -h|--help)
            echo "Uso: $0 [--sem-menu]"
            echo "  --sem-menu  Nao troca o menu do painel nem os atalhos Super_L/<Super>s."
            exit 0
            ;;
        *)
            echo "Opcao desconhecida: $arg" >&2
            echo "Uso: $0 [--sem-menu]" >&2
            exit 1
            ;;
    esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKUP_ROOT="$HOME/.local/share/win11-backup"
MANIFEST_FILE="$BACKUP_ROOT/manifest.txt"

mkdir -p "$BACKUP_ROOT"
touch "$MANIFEST_FILE"

registrar_manifesto() {
    local linha
    for linha in "$@"; do
        [[ -n "$linha" ]] || continue
        if ! grep -qxF "$linha" "$MANIFEST_FILE" 2>/dev/null; then
            printf '%s\n' "$linha" >> "$MANIFEST_FILE"
        fi
    done
}

# Copia arquivo substituindo @HOME@ por $HOME de forma segura (aceita espacos, &, |, \).
copiar_com_home() {
    local src="$1"
    local dst="$2"
    python3 - "$src" "$dst" <<'PYEOF'
import os
import sys

src, dst = sys.argv[1], sys.argv[2]
home = os.environ.get("HOME", "")
with open(src, "r", encoding="utf-8") as fh:
    content = fh.read()
content = content.replace("@HOME@", home)
os.makedirs(os.path.dirname(dst), exist_ok=True)
with open(dst, "w", encoding="utf-8") as fh:
    fh.write(content)
PYEOF
}

exigir_arquivo() {
    local path="$1"
    if [[ ! -f "$path" ]]; then
        echo "Erro: arquivo esperado nao encontrado apos copia: $path" >&2
        exit 1
    fi
}

exigir_dir() {
    local path="$1"
    if [[ ! -d "$path" ]]; then
        echo "Erro: diretorio esperado nao encontrado apos copia: $path" >&2
        exit 1
    fi
}

# Funcao auxiliar idempotente para xfconf-query:
# atualiza se existir, ou cria com -n -t caso nao exista.
xfset() {
    local channel="$1"
    local prop="$2"
    local type="$3"
    local value="$4"

    if xfconf-query -c "$channel" -p "$prop" >/dev/null 2>&1; then
        xfconf-query -c "$channel" -p "$prop" -s "$value"
    else
        xfconf-query -c "$channel" -p "$prop" -n -t "$type" -s "$value"
    fi
}

echo "[1/5] Copiando arquivos para $HOME..."

# Tema (procura tema/, themes/, theme/ ou Win11-Light/)
THEME_COPIADO=0
for cand in \
    "$SCRIPT_DIR/tema/Win11-Light" \
    "$SCRIPT_DIR/tema" \
    "$SCRIPT_DIR/themes/Win11-Light" \
    "$SCRIPT_DIR/theme/Win11-Light" \
    "$SCRIPT_DIR/Win11-Light"; do
    if [[ -d "$cand" ]]; then
        if [[ "$cand" == "$SCRIPT_DIR/tema" ]] && [[ ! -d "$cand/gtk-3.0" && ! -f "$cand/index.theme" ]]; then
            continue
        fi
        mkdir -p "$HOME/.themes/Win11-Light"
        cp -a "$cand/." "$HOME/.themes/Win11-Light/"
        exigir_dir "$HOME/.themes/Win11-Light"
        registrar_manifesto ".themes/Win11-Light"
        THEME_COPIADO=1
        break
    fi
done
if [[ "$THEME_COPIADO" -eq 0 ]]; then
    echo "Erro: pasta do tema Win11-Light nao encontrada (procurado em tema/, themes/, theme/ e Win11-Light/)." >&2
    exit 1
fi

# GTK 3 user CSS e gerado/atualizado por barra.sh (apenas o bloco inicio/fim win11)

# Scripts binarios em ~/.local/bin
if [[ -d "$SCRIPT_DIR/bin" ]]; then
    mkdir -p "$HOME/.local/bin"
    BIN_COUNT=0
    for f in "$SCRIPT_DIR/bin/"*; do
        [[ -f "$f" ]] || continue
        base="$(basename "$f")"
        cp -a "$f" "$HOME/.local/bin/$base"
        exigir_arquivo "$HOME/.local/bin/$base"
        registrar_manifesto ".local/bin/$base"
        BIN_COUNT=$((BIN_COUNT + 1))
    done
    if [[ "$BIN_COUNT" -eq 0 ]]; then
        echo "Erro: nenhum script encontrado em $SCRIPT_DIR/bin." >&2
        exit 1
    fi
    find "$HOME/.local/bin" -maxdepth 1 -type f -name 'win11-*' -exec chmod +x {} +
fi

# Biblioteca do app Configuracoes (somente *.py, sem __pycache__)
SETTINGS_DST="$HOME/.local/share/win11-settings"
if [[ -d "$SCRIPT_DIR/settings-lib" ]]; then
    mkdir -p "$SETTINGS_DST"
    rm -rf "$SETTINGS_DST/__pycache__"
    SETTINGS_COUNT=0
    for f in "$SCRIPT_DIR/settings-lib/"*.py; do
        [[ -f "$f" ]] || continue
        base="$(basename "$f")"
        cp -a "$f" "$SETTINGS_DST/$base"
        exigir_arquivo "$SETTINGS_DST/$base"
        SETTINGS_COUNT=$((SETTINGS_COUNT + 1))
    done
    if [[ "$SETTINGS_COUNT" -eq 0 ]]; then
        echo "Erro: nenhum arquivo .py encontrado em $SCRIPT_DIR/settings-lib." >&2
        exit 1
    fi
    registrar_manifesto ".local/share/win11-settings"
else
    echo "Erro: pasta $SCRIPT_DIR/settings-lib nao encontrada." >&2
    exit 1
fi

# Copia restaurar.sh para ~/.local/share/win11-settings/restaurar.sh
if [[ -f "$SCRIPT_DIR/restaurar.sh" ]]; then
    mkdir -p "$SETTINGS_DST"
    cp -a "$SCRIPT_DIR/restaurar.sh" "$SETTINGS_DST/restaurar.sh"
    chmod +x "$SETTINGS_DST/restaurar.sh"
    exigir_arquivo "$SETTINGS_DST/restaurar.sh"
else
    echo "Erro: $SCRIPT_DIR/restaurar.sh nao encontrado." >&2
    exit 1
fi

# Biblioteca do app Menu Iniciar (somente *.py, sem __pycache__)
START_DST="$HOME/.local/share/win11-start"
if [[ -d "$SCRIPT_DIR/start-lib" ]]; then
    mkdir -p "$START_DST"
    rm -rf "$START_DST/__pycache__"
    START_COUNT=0
    for f in "$SCRIPT_DIR/start-lib/"*.py; do
        [[ -f "$f" ]] || continue
        base="$(basename "$f")"
        cp -a "$f" "$START_DST/$base"
        exigir_arquivo "$START_DST/$base"
        START_COUNT=$((START_COUNT + 1))
    done
    if [[ "$START_COUNT" -eq 0 ]]; then
        echo "Erro: nenhum arquivo .py encontrado em $SCRIPT_DIR/start-lib." >&2
        exit 1
    fi
    registrar_manifesto ".local/share/win11-start"
else
    echo "Erro: pasta $SCRIPT_DIR/start-lib nao encontrada." >&2
    exit 1
fi

# Biblioteca do app Gerenciador de Tarefas (somente *.py, sem __pycache__)
TAREFAS_DST="$HOME/.local/share/win11-tarefas"
if [[ -d "$SCRIPT_DIR/tarefas-lib" ]]; then
    mkdir -p "$TAREFAS_DST"
    rm -rf "$TAREFAS_DST/__pycache__"
    TAREFAS_COUNT=0
    for f in "$SCRIPT_DIR/tarefas-lib/"*.py; do
        [[ -f "$f" ]] || continue
        base="$(basename "$f")"
        cp -a "$f" "$TAREFAS_DST/$base"
        exigir_arquivo "$TAREFAS_DST/$base"
        TAREFAS_COUNT=$((TAREFAS_COUNT + 1))
    done
    if [[ "$TAREFAS_COUNT" -eq 0 ]]; then
        echo "Erro: nenhum arquivo .py encontrado em $SCRIPT_DIR/tarefas-lib." >&2
        exit 1
    fi
    registrar_manifesto ".local/share/win11-tarefas"
else
    echo "Erro: pasta $SCRIPT_DIR/tarefas-lib nao encontrada." >&2
    exit 1
fi

# Arquivos .desktop locais (substitui @HOME@ e ignora atalhos fora do pacote)
MANIFEST_DESKTOPS="$SETTINGS_DST/copied-desktops.txt"
: > "$MANIFEST_DESKTOPS"
if [[ -d "$SCRIPT_DIR/applications" ]]; then
    mkdir -p "$HOME/.local/share/applications"
    for f in "$SCRIPT_DIR/applications/"*.desktop; do
        [[ -f "$f" ]] || continue
        base="$(basename "$f")"
        case "$base" in
            com.anthropic.Claude.desktop|webapp-OnlineChat4519.desktop)
                echo "  Ignorando $base (fora do pacote)."
                continue
                ;;
        esac
        copiar_com_home "$f" "$HOME/.local/share/applications/$base"
        exigir_arquivo "$HOME/.local/share/applications/$base"
        printf '%s\n' "$base" >> "$MANIFEST_DESKTOPS"
        registrar_manifesto ".local/share/applications/$base"
    done
    # Versao anterior deste pacote usava xed.desktop e duplicava o Bloco de Notas
    antigo="$HOME/.local/share/applications/xed.desktop"
    if [[ -f "$antigo" && -f "$SCRIPT_DIR/applications/org.x.editor.desktop" ]] && cmp -s "$antigo" "$SCRIPT_DIR/applications/org.x.editor.desktop"; then
        rm -f "$antigo"
    fi
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
    fi
fi

# Icones
for cand in "$SCRIPT_DIR/icons" "$SCRIPT_DIR/icones"; do
    if [[ -d "$cand" ]]; then
        mkdir -p "$HOME/.local/share/icons"
        cp -a "$cand/." "$HOME/.local/share/icons/"
        exigir_dir "$HOME/.local/share/icons"
        if [[ -f "$cand/win11-start.svg" ]]; then
            registrar_manifesto ".local/share/icons/win11-start.svg"
        fi
        break
    fi
done

# Terminal (copia terminalrc por compatibilidade, mas xfce4-terminal 1.1.3 usa xfconf)
if [[ -f "$SCRIPT_DIR/terminalrc" ]]; then
    mkdir -p "$HOME/.config/xfce4/terminal"
    cp -a "$SCRIPT_DIR/terminalrc" "$HOME/.config/xfce4/terminal/terminalrc"
    exigir_arquivo "$HOME/.config/xfce4/terminal/terminalrc"
fi

# Scripts das telas do sistema (sem __pycache__)
SISTEMA_DST="$HOME/.local/share/win11-sistema"
if [[ -d "$SCRIPT_DIR/sistema" ]]; then
    mkdir -p "$SISTEMA_DST"
    cp -a "$SCRIPT_DIR/sistema/." "$SISTEMA_DST/"
    find "$SISTEMA_DST" -type d -name '__pycache__' -exec rm -rf {} +
    exigir_dir "$SISTEMA_DST"
    registrar_manifesto ".local/share/win11-sistema"
fi

if ! command -v xfconf-query >/dev/null 2>&1; then
    echo "Aviso: xfconf-query nao encontrado; pulando ajustes xfconf." >&2
    exit 0
fi

echo "[2/5] Aplicando configuracoes do gerenciador de janelas, Thunar e Terminal..."

# Tema GTK, icones e decoracao de janela
xfset xsettings /Net/ThemeName string Win11-Light
if [[ -f "$HOME/.local/share/icons/Win11/index.theme" || -f "$HOME/.icons/Win11/index.theme" || -f /usr/share/icons/Win11/index.theme ]]; then
    xfset xsettings /Net/IconThemeName string Win11
else
    echo "Aviso: conjunto de icones Win11 nao encontrado; mantendo os icones atuais."
    echo "       Veja 'Icones' no README e rode ./instalar.sh de novo depois."
fi
xfset xfwm4 /general/theme string Win11-Light
xfset xfwm4 /general/button_layout string "O|HMC"

# xfwm4: icone do app na barra de titulo
xfset xfwm4 /general/show_app_icon bool true

# Thunar: barra de endereco, painel lateral de atalhos, icone 24, titulo curto
xfset thunar /last-side-pane string ThunarShortcutsPane
xfset thunar /shortcuts-icon-size string THUNAR_ICON_SIZE_24
xfset thunar /misc-full-path-in-title bool false

# xfce4-terminal 1.1.3 ignora terminalrc: aplicar via xfconf
xfset xfce4-terminal /color-palette string "#0c0c0c;#c50f1f;#13a10e;#c19c00;#0037da;#881798;#3a96dd;#cccccc;#767676;#e74856;#16c60c;#f9f1a5;#3b78ff;#b4009e;#61d6d6;#f2f2f2"
xfset xfce4-terminal /color-foreground string "#cccccc"
xfset xfce4-terminal /color-background string "#0c0c0c"
xfset xfce4-terminal /font-name string "Monospace 10"
xfset xfce4-terminal /misc-menubar-default bool false
xfset xfce4-terminal /font-use-system bool false

echo "[3/5] Aplicando configuracoes da area de trabalho e atalho de energia..."

# xfce4-desktop: esconder duplicata de Sistema de arquivos e removiveis; manter menu
xfset xfce4-desktop /desktop-icons/file-icons/show-filesystem bool false
xfset xfce4-desktop /desktop-icons/file-icons/show-removable bool false
xfset xfce4-desktop /desktop-menu/show bool true

# Atalhos de teclado (nao mexer em <Super>v)
START_CMD="$HOME/.local/bin/win11-start"
POWER_CMD="$HOME/.local/bin/win11-power-menu"
QS_CMD="$HOME/.local/bin/win11-quick-settings"

xfset xfce4-keyboard-shortcuts "/commands/custom/<Primary><Alt>Delete" string "$POWER_CMD"
xfset xfce4-keyboard-shortcuts "/commands/custom/<Super>a" string "$QS_CMD"

if [[ "$SEM_MENU" -eq 0 ]]; then
    echo "[4/5] Configurando atalhos do menu win11-start..."

    xfset xfce4-keyboard-shortcuts "/commands/custom/Super_L" string "$START_CMD"
    xfset xfce4-keyboard-shortcuts "/commands/custom/<Super>s" string "$START_CMD"

    # Menu pronto e escondido desde o login (abre em ~0,2 s em vez de ~1 s)
    mkdir -p "$HOME/.config/autostart"
    cat > "$HOME/.config/autostart/win11-start.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Menu Iniciar
Comment=Deixa o menu Iniciar pronto para abrir na hora
Exec="$START_CMD" --residente
OnlyShowIn=XFCE;
Terminal=false
X-XFCE-Autostart-Override=true
EOF
    registrar_manifesto ".config/autostart/win11-start.desktop"
    if [[ -n "${DISPLAY:-}" ]]; then
        setsid "$START_CMD" --residente >/dev/null 2>&1 < /dev/null &
    fi

    echo "[5/5] Montando a barra propria e reabrindo o painel XFCE..."
    if [[ -f "$SCRIPT_DIR/barra.sh" ]]; then
        bash "$SCRIPT_DIR/barra.sh"   # fecha, monta painel proprio e reabre o painel
    fi
else
    echo "[4/5] Opcao --sem-menu ativa: mantendo plugin do menu e atalhos Super_L/<Super>s."
    echo "[5/5] Configurando apenas atalhos de captura de tela..."
    [[ -f "$SCRIPT_DIR/barra.sh" ]] && bash "$SCRIPT_DIR/barra.sh" --so-teclas
fi

# Explorador sem barra de menus (F10 / botao de menu continuam disponiveis)
xfset thunar /last-menubar-visible bool false
xfset thunar /misc-window-title-style string THUNAR_WINDOW_TITLE_STYLE_FOLDER_NAME_WITHOUT_THUNAR_SUFFIX

# Touchpad como no Windows: um toque clica, dois dedos = botao direito.
# Gravado no XFCE (xfsettingsd reaplica a cada login).
if command -v xinput >/dev/null 2>&1; then
    while IFS= read -r nome; do
        chave="$(printf '%s' "$nome" | tr ' ' '_' | tr -cd 'A-Za-z0-9_-')"
        [[ -n "$chave" ]] && xfset pointers "/$chave/Properties/libinput_Tapping_Enabled" int 1
    done < <(xinput list --name-only | sed 's/^[^A-Za-z0-9]*//' | grep -i 'touchpad' || true)
fi

if [[ -f "$SCRIPT_DIR/explorador.sh" ]]; then
    bash "$SCRIPT_DIR/explorador.sh"
fi
if [[ -f "$SCRIPT_DIR/area-trabalho.sh" ]]; then
    bash "$SCRIPT_DIR/area-trabalho.sh"
fi
echo "Concluido com sucesso."
