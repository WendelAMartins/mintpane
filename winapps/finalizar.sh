#!/usr/bin/env bash
# Script minimo para finalizar uma execucao do Wine sem manter Python/GTK residente.
# Uso: finalizar.sh PID WINEPREFIX TEMP_LINK ATALHOS_PY
# Todos os parametros sao posicionais (sem interpolacao de texto de arquivo).

set -u

PID="${1:-}"
PFX="${2:-}"
TEMP_LINK="${3:-}"
ATALHOS_PY="${4:-}"

# 1) Aguardar o processo principal terminar (polling leve sem manter GTK aberto)
if [[ -n "$PID" ]]; then
    while kill -0 "$PID" 2>/dev/null; do
        sleep 1
    done
fi

ajustar_atalhos() {
    if [[ -n "$ATALHOS_PY" && -f "$ATALHOS_PY" ]] && command -v python3 >/dev/null 2>&1; then
        python3 "$ATALHOS_PY" >/dev/null 2>&1 || true
    fi
}

# Ja deixa o atalho pronto: quem marca "Executar agora" mantem o Wine aberto por horas
ajustar_atalhos

# 2) Aguardar todos os processos filhos do mesmo WINEPREFIX (instaladores que abrem 2o processo)
if [[ -n "$PFX" ]] && command -v wineserver >/dev/null 2>&1; then
    WINEPREFIX="$PFX" wineserver -w 2>/dev/null || true
fi

# 3) Apagar unidade temporaria somente depois do wineserver terminar
if [[ -n "$TEMP_LINK" && -L "$TEMP_LINK" ]]; then
    rm -f "$TEMP_LINK" 2>/dev/null || true
fi

# 4) Atualizar atalhos do menu e Area de Trabalho
ajustar_atalhos

exit 0
