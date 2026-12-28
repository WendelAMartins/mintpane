#!/bin/bash
# Instala o suporte a programas do Windows (Wine) e as ferramentas do GitHub.
# Só repositórios já configurados no sistema. Uso: sudo bash preparar-programas.sh
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Rode com: sudo bash $0"; exit 1; }
dpkg --add-architecture i386
apt-get update
PACOTES=(wine wine64 wine32:i386 icoutils python3-fonttools git gh)
# Em variavel: "apt | grep -q" com pipefail falha ao acaso (SIGPIPE) e pularia esta trava
SIMULACAO="$(apt-get -s install "${PACOTES[@]}")"
if grep -q '^Remv' <<< "$SIMULACAO"; then
    echo "Parei: a instalação removeria pacotes do sistema."
    grep '^Remv' <<< "$SIMULACAO"
    exit 1
fi
apt-get install -y "${PACOTES[@]}"
echo; echo "Pronto. $(wine --version 2>/dev/null)"
