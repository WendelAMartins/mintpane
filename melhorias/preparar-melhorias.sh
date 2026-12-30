#!/usr/bin/env bash
set -euo pipefail

# Instala apenas os pacotes necessarios para as melhorias Win11.
# Uso: sudo bash melhorias/preparar-melhorias.sh

if [[ "${EUID}" -ne 0 ]]; then
    echo "Erro: execute este script com sudo:" >&2
    echo "  sudo bash $0" >&2
    exit 1
fi

PACOTES=(
    xfce4-clipman
    xfce4-clipman-plugin
    fonts-crosextra-carlito
    fonts-crosextra-caladea
    xclip
)

echo "Verificando instalacao dos pacotes (simulacao)..."
SIMULACAO=""
if ! SIMULACAO="$(LC_ALL=C DEBIAN_FRONTEND=noninteractive apt-get -s install --no-install-recommends "${PACOTES[@]}" 2>&1)"; then
    echo "Erro: a simulacao do apt falhou:" >&2
    echo "$SIMULACAO" >&2
    echo "Se algum pacote nao foi encontrado, rode 'sudo apt update' e tente novamente." >&2
    exit 1
fi

if grep -qE '^(Remv|Purg) ' <<< "$SIMULACAO"; then
    echo "Abortado: a instalacao removeria pacotes do sistema:" >&2
    grep -E '^(Remv|Purg) ' <<< "$SIMULACAO" >&2
    exit 1
fi

echo "Simulacao segura. Nenhum pacote sera removido."
echo "Instalando: ${PACOTES[*]}"
echo "Se houver outra atualizacao em andamento, este comando espera ela terminar."
DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=-1 install -y --no-install-recommends "${PACOTES[@]}"
echo "Pronto. Pacotes instalados com sucesso."
