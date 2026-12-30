#!/bin/bash
# Otimizacao para computadores com pouca memoria. Uso:
#   sudo bash otimizar-sistema.sh            aplica
#   sudo bash otimizar-sistema.sh --desfazer volta ao que era
# Nao mexe em seguranca, atualizacoes, firewall nem no GRUB. So cria arquivos proprios em /etc.
set -euo pipefail
RAIZ="${RAIZ:-}"   # so para testes
TMPF="$RAIZ/etc/tmpfiles.d/win11-zswap.conf"
MODS="$RAIZ/etc/modules-load.d/win11-zswap.conf"
SYSC="$RAIZ/etc/sysctl.d/99-win11-memoria.conf"
CHROME="$RAIZ/etc/opt/chrome/policies/recommended/win11-economia.json"
CHROMIUM="$RAIZ/etc/chromium/policies/recommended/win11-economia.json"
BRAVE="$RAIZ/etc/brave/policies/recommended/win11-economia.json"
EDGE="$RAIZ/etc/opt/edge/policies/recommended/win11-economia.json"
JOURNAL="$RAIZ/etc/systemd/journald.conf.d/99-win11-journal.conf"
Z=/sys/module/zswap/parameters

[[ -n "$RAIZ" || $EUID -eq 0 ]] || { echo "Use: sudo bash $0"; exit 1; }

if [[ "${1:-}" == "--desfazer" ]]; then
    rm -f "$TMPF" "$MODS" "$SYSC" "$CHROME" "$CHROMIUM" "$BRAVE" "$EDGE" "$JOURNAL"
    if [[ -z "$RAIZ" ]]; then
        [[ -w $Z/enabled ]] && echo N > $Z/enabled
        sysctl -q vm.page-cluster=3
        systemctl try-restart systemd-journald || true
    fi
    echo "Desfeito. O que ja esta comprimido sai aos poucos; reiniciar limpa tudo."
    exit 0
fi

mkdir -p "$(dirname "$TMPF")" "$(dirname "$MODS")" "$(dirname "$SYSC")" "$(dirname "$CHROME")" "$(dirname "$CHROMIUM")" "$(dirname "$BRAVE")" "$(dirname "$EDGE")" "$(dirname "$JOURNAL")"

# 1) zswap: comprime na memoria o que iria para o disco (lz4 = rapido em CPU fraca)
if [[ -d $Z ]] && [[ -n "$(swapon --noheadings --show=NAME | grep -v zram || true)" ]]; then
    echo lz4 > "$MODS"
    cat > "$TMPF" <<T
w- $Z/compressor - - - - lz4
w- $Z/zpool - - - - zsmalloc
w- $Z/max_pool_percent - - - - 20
w- $Z/enabled - - - - Y
T
    # Com memoria comprimida, ler paginas vizinhas adiantado so gasta CPU
    echo "vm.page-cluster = 0" > "$SYSC"
    if [[ -z "$RAIZ" ]]; then
        modprobe lz4
        systemd-tmpfiles --create "$TMPF"
        sysctl -q -p "$SYSC"
        echo "zswap: $(cat $Z/enabled) $(cat $Z/compressor) $(cat $Z/zpool)"
    fi
else
    echo "Sem swap em disco ou sem zswap: etapa de memoria pulada."
fi

# 2) Chrome/Chromium/Brave/Edge: valores RECOMENDADOS (a pessoa continua podendo mudar nas configuracoes)
#    - economia de memoria: descarrega abas paradas
#    - nao continuar rodando escondido depois de fechar
cat > "$CHROME" <<J
{
  "HighEfficiencyModeEnabled": true,
  "BackgroundModeEnabled": false
}
J
cp "$CHROME" "$CHROMIUM"
cp "$CHROME" "$BRAVE"
cp "$CHROME" "$EDGE"
chmod 644 "$CHROME" "$CHROMIUM" "$BRAVE" "$EDGE"

# 3) Registros do sistema (journald): limita o uso em disco e memoria
cat > "$JOURNAL" <<C
[Journal]
SystemMaxUse=200M
RuntimeMaxUse=32M
C
chmod 644 "$JOURNAL"
if [[ -z "$RAIZ" ]]; then
    systemctl try-restart systemd-journald || true
fi

echo "Pronto. Feche e abra o navegador para valer."
