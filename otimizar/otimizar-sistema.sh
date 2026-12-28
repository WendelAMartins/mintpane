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
JOURN="$RAIZ/etc/systemd/journald.conf.d/99-win11-journal.conf"
ZRAMC="$RAIZ/etc/systemd/zram-generator.conf.d/99-win11-zram.conf"
CHROME="$RAIZ/etc/opt/chrome/policies/recommended/win11-economia.json"
CHROMIUM="$RAIZ/etc/chromium/policies/recommended/win11-economia.json"
BRAVE="$RAIZ/etc/brave/policies/recommended/win11-economia.json"
EDGE="$RAIZ/etc/opt/edge/policies/recommended/win11-economia.json"
Z=/sys/module/zswap/parameters

[[ -n "$RAIZ" || $EUID -eq 0 ]] || { echo "Use: sudo bash $0"; exit 1; }

if [[ "${1:-}" == "--desfazer" ]]; then
    rm -f "$TMPF" "$MODS" "$SYSC" "$JOURN" "$ZRAMC" "$CHROME" "$CHROMIUM" "$BRAVE" "$EDGE"
    if [[ -z "$RAIZ" ]]; then
        [[ -w $Z/enabled ]] && echo N > "$Z/enabled"
        sysctl -q vm.page-cluster=3 vm.vfs_cache_pressure=100 vm.dirty_background_ratio=10 vm.dirty_ratio=20 || true
        if command -v systemctl >/dev/null 2>&1; then
            systemctl try-restart systemd-journald >/dev/null 2>&1 || true
        fi
    fi
    echo "Desfeito. O que ja esta comprimido sai aos poucos; reiniciar limpa tudo."
    exit 0
fi

mkdir -p \
    "$(dirname "$TMPF")" \
    "$(dirname "$MODS")" \
    "$(dirname "$SYSC")" \
    "$(dirname "$JOURN")" \
    "$(dirname "$CHROME")" \
    "$(dirname "$CHROMIUM")" \
    "$(dirname "$BRAVE")" \
    "$(dirname "$EDGE")"

# 1) zswap (quando ha swap em disco) ou configuracao zram-generator (quando nao ha swap)
if [[ -d $Z ]] && [[ -n "$(swapon --noheadings --show=NAME 2>/dev/null | grep -v zram || true)" ]]; then
    echo lz4 > "$MODS"
    cat > "$TMPF" <<T
w- $Z/compressor - - - - lz4
w- $Z/zpool - - - - zsmalloc
w- $Z/max_pool_percent - - - - 20
w- $Z/enabled - - - - Y
T
    cat > "$SYSC" <<S
# Com memoria comprimida, ler paginas vizinhas adiantado so gasta CPU
vm.page-cluster = 0
vm.vfs_cache_pressure = 100
vm.dirty_background_ratio = 5
vm.dirty_ratio = 10
S
    if [[ -z "$RAIZ" ]]; then
        modprobe lz4
        systemd-tmpfiles --create "$TMPF"
        sysctl -q -p "$SYSC"
        echo "zswap: $(cat "$Z/enabled") $(cat "$Z/compressor") $(cat "$Z/zpool")"
    fi
else
    cat > "$SYSC" <<S
vm.vfs_cache_pressure = 100
vm.dirty_background_ratio = 5
vm.dirty_ratio = 10
S
    if [[ -z "$RAIZ" ]]; then
        sysctl -q -p "$SYSC" || true
    fi
    if [[ -f /usr/lib/systemd/system-generators/zram-generator || -f /lib/systemd/system-generators/zram-generator ]]; then
        mkdir -p "$(dirname "$ZRAMC")"
        cat > "$ZRAMC" <<ZR
[zram0]
zram-size = ram / 2
compression-algorithm = lz4
ZR
        echo "Sem swap em disco: zram-generator configurado (ativa ao reiniciar)."
    else
        echo "Sem swap em disco ou sem zswap: etapa de memoria compactada pulada."
    fi
fi

# 2) Limita logs do systemd-journald em RAM e disco
cat > "$JOURN" <<JN
[Journal]
RuntimeMaxUse=16M
SystemMaxUse=100M
JN
chmod 644 "$JOURN"
if [[ -z "$RAIZ" ]] && command -v systemctl >/dev/null 2>&1; then
    systemctl try-restart systemd-journald >/dev/null 2>&1 || true
fi

# 3) Navegadores Chromium: valores RECOMENDADOS (a pessoa continua podendo mudar nas configuracoes)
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
echo "Pronto. Feche e abra o navegador para valer."
