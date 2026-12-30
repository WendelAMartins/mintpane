#!/bin/bash
# Otimiza icones da bandeja no XFCE para nao deixar processos parados em memoria.
# Uso:
#   bash otimizar/otimizar-bandeja.sh            aplica (sem sudo)
#   bash otimizar/otimizar-bandeja.sh --desfazer volta ao que era (sem sudo)
set -euo pipefail

if [[ "${EUID}" -eq 0 ]]; then
    echo "Erro: nao execute este script com sudo ou como root." >&2
    exit 1
fi

MODO="aplicar"
case "${1:-}" in
    "")
        ;;
    --desfazer)
        MODO="desfazer"
        ;;
    -h|--help)
        echo "Uso: bash $0 [--desfazer]"
        exit 0
        ;;
    *)
        echo "Opcao desconhecida: $1" >&2
        exit 1
        ;;
esac

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FONTE_BIN="${SCRIPT_DIR}/win11-bandeja"
MARCA="# win11-bandeja"

BIN_DIR="$HOME/.local/bin"
BIN_ARQ="$BIN_DIR/win11-bandeja"
AUTOSTART_DIR="$HOME/.config/autostart"
AUTOSTART_PROPRIO="$AUTOSTART_DIR/win11-bandeja.desktop"
SHARE_DIR="$HOME/.local/share/win11-bandeja"
ORIG_DIR="$SHARE_DIR/original"
IGNORAR_ARQ="$SHARE_DIR/ignorar"
STATE_DIR="$HOME/.local/state/win11-bandeja"
ESTADO_ARQ="$STATE_DIR/atualizacoes.json"
CACHE_ESTADO_ARQ="$STATE_DIR/refresh-cache.json"
SYSTEMD_USER_DIR="$HOME/.config/systemd/user"
SERVICE_ARQ="$SYSTEMD_USER_DIR/win11-atualizacoes.service"
TIMER_ARQ="$SYSTEMD_USER_DIR/win11-atualizacoes.timer"

APPLETS=(
    "mintupdate.desktop|Gerenciador de Atualizações"
    "blueman.desktop|Bluetooth"
    "print-applet.desktop|Impressoras"
)

garantir_nao_link() {
    local alvo="$1"
    if [[ -L "$alvo" ]]; then
        echo "Erro: caminho e um link simbolico, recusando mexer: $alvo" >&2
        exit 1
    fi
}

criar_pasta_segura() {
    local pasta="$1"
    local modo="${2:-0755}"
    garantir_nao_link "$pasta"
    if [[ ! -d "$pasta" ]]; then
        mkdir -p "$pasta"
        chmod "$modo" "$pasta"
    fi
}

gravar_seguro() {
    local destino="$1"
    local modo="$2"
    local pasta
    pasta="$(dirname "$destino")"
    garantir_nao_link "$pasta"
    garantir_nao_link "$destino"
    local tmp
    tmp="$(mktemp "${pasta}/.win11-bandeja.XXXXXX")"
    if ! cat > "$tmp"; then
        rm -f "$tmp"
        exit 1
    fi
    chmod "$modo" "$tmp"
    garantir_nao_link "$destino"
    mv -f "$tmp" "$destino"
}

tem_marca() {
    local arq="$1"
    [[ -f "$arq" && ! -L "$arq" ]] && [[ "$(head -n 1 "$arq" || true)" == "$MARCA" ]]
}

remover_se_nosso() {
    local arq="$1"
    if [[ -L "$arq" ]]; then
        echo "Aviso: link simbolico ignorado: $arq" >&2
        return 0
    fi
    if tem_marca "$arq"; then
        rm -f -- "$arq"
    fi
}

registrar_ignorado() {
    local nome="$1"
    if [[ -f "$IGNORAR_ARQ" && ! -L "$IGNORAR_ARQ" ]]; then
        if grep -qxF "$nome" "$IGNORAR_ARQ"; then
            return 0
        fi
        { cat "$IGNORAR_ARQ"; printf '%s\n' "$nome"; } | gravar_seguro "$IGNORAR_ARQ" 0644
    else
        printf '%s\n' "$nome" | gravar_seguro "$IGNORAR_ARQ" 0644
    fi
}

if [[ "$MODO" == "desfazer" ]]; then
    if command -v systemctl >/dev/null 2>&1; then
        systemctl --user disable --now win11-atualizacoes.timer >/dev/null 2>&1 || true
        systemctl --user stop win11-atualizacoes.service >/dev/null 2>&1 || true
    fi

    remover_se_nosso "$TIMER_ARQ"
    remover_se_nosso "$SERVICE_ARQ"

    if command -v systemctl >/dev/null 2>&1; then
        systemctl --user daemon-reload >/dev/null 2>&1 || true
    fi

    remover_se_nosso "$AUTOSTART_PROPRIO"

    for item in "${APPLETS[@]}"; do
        nome="${item%%|*}"
        destino="$AUTOSTART_DIR/$nome"
        backup="$ORIG_DIR/$nome"
        remover_se_nosso "$destino"
        if [[ -f "$backup" && ! -L "$backup" ]]; then
            garantir_nao_link "$destino"
            gravar_seguro "$destino" 0644 < "$backup"
            rm -f -- "$backup"
        fi
    done

    if [[ -f "$BIN_ARQ" && ! -L "$BIN_ARQ" ]]; then
        rm -f -- "$BIN_ARQ"
    fi
    if [[ -f "$ESTADO_ARQ" && ! -L "$ESTADO_ARQ" ]]; then
        rm -f -- "$ESTADO_ARQ"
    fi
    if [[ -f "$CACHE_ESTADO_ARQ" && ! -L "$CACHE_ESTADO_ARQ" ]]; then
        rm -f -- "$CACHE_ESTADO_ARQ"
    fi
    if [[ -f "$IGNORAR_ARQ" && ! -L "$IGNORAR_ARQ" ]]; then
        rm -f -- "$IGNORAR_ARQ"
    fi

    rmdir "$ORIG_DIR" 2>/dev/null || true
    rmdir "$SHARE_DIR" 2>/dev/null || true
    rmdir "$STATE_DIR" 2>/dev/null || true

    echo "Pronto. Os icones voltam ao normal no proximo login."
    exit 0
fi

if [[ ! -f "$FONTE_BIN" ]]; then
    echo "Erro: arquivo nao encontrado: $FONTE_BIN" >&2
    exit 1
fi

criar_pasta_segura "$BIN_DIR" 0755
criar_pasta_segura "$AUTOSTART_DIR" 0755
criar_pasta_segura "$SHARE_DIR" 0700
criar_pasta_segura "$ORIG_DIR" 0700
criar_pasta_segura "$SYSTEMD_USER_DIR" 0755

gravar_seguro "$BIN_ARQ" 0755 < "$FONTE_BIN"

for item in "${APPLETS[@]}"; do
    nome="${item%%|*}"
    titulo="${item#*|}"
    destino="$AUTOSTART_DIR/$nome"
    backup="$ORIG_DIR/$nome"

    garantir_nao_link "$destino"
    if [[ -f "$destino" ]] && ! tem_marca "$destino"; then
        if [[ ! -e "$backup" && ! -L "$backup" ]]; then
            gravar_seguro "$backup" 0644 < "$destino"
        fi
        if grep -qiE '^[[:space:]]*Hidden[[:space:]]*=[[:space:]]*true[[:space:]]*$' "$destino"; then
            registrar_ignorado "$nome"
            echo "Mantido desligado (ja estava assim): $nome"
            continue
        fi
    fi

    gravar_seguro "$destino" 0644 <<EOF
$MARCA
[Desktop Entry]
Type=Application
Name=$titulo
Hidden=true
EOF
done

gravar_seguro "$AUTOSTART_PROPRIO" 0644 <<EOF
$MARCA
[Desktop Entry]
Type=Application
Name=Bandeja sob demanda (Win11)
Exec="$BIN_ARQ" --login
OnlyShowIn=XFCE;
Terminal=false
Hidden=false
EOF

gravar_seguro "$SERVICE_ARQ" 0644 <<EOF
$MARCA
[Unit]
Description=Verifica atualizacoes do sistema (Win11)

[Service]
Type=oneshot
Nice=19
IOSchedulingClass=idle
ExecStart="%h/.local/bin/win11-bandeja" --atualizacoes
EOF

gravar_seguro "$TIMER_ARQ" 0644 <<EOF
$MARCA
[Unit]
Description=Agenda verificacao de atualizacoes do sistema (Win11)

[Timer]
OnStartupSec=10min
OnUnitActiveSec=12h

[Install]
WantedBy=timers.target
EOF

if command -v systemctl >/dev/null 2>&1; then
    if systemctl --user daemon-reload >/dev/null 2>&1 \
        && systemctl --user enable --now win11-atualizacoes.timer >/dev/null 2>&1; then
        echo "Timer de atualizacoes ativado (a cada 12 horas)."
    else
        echo "Aviso: systemd de usuario indisponivel nesta sessao. Ative depois com:" >&2
        echo "  systemctl --user daemon-reload && systemctl --user enable --now win11-atualizacoes.timer" >&2
    fi
else
    echo "Aviso: systemctl nao encontrado; o timer de atualizacoes nao foi ativado." >&2
fi

echo "Pronto. Nada foi encerrado agora: vale a partir do proximo login."
echo "Para desfazer: bash otimizar/otimizar-bandeja.sh --desfazer"
