#!/bin/bash
# Otimiza a inicializacao do sistema (servicos sem uso e espera do GRUB).
# Uso:
#   sudo bash otimizar/otimizar-inicio.sh            aplica
#   sudo bash otimizar/otimizar-inicio.sh --desfazer volta ao que era
set -euo pipefail
umask 022

RAIZ="${RAIZ:-}"   # so para testes
[[ -n "$RAIZ" || $EUID -eq 0 ]] || { echo "Use: sudo bash $0" >&2; exit 1; }

MODO="aplicar"
case "${1:-}" in
    "")
        ;;
    --desfazer)
        MODO="desfazer"
        ;;
    -h|--help)
        echo "Uso: sudo bash $0 [--desfazer]"
        exit 0
        ;;
    *)
        echo "Opcao desconhecida: $1" >&2
        exit 1
        ;;
esac

ESTADO_DIR="$RAIZ/var/lib/win11-otimizar"
REG_SERVICOS="$ESTADO_DIR/inicio-servicos"
GRUB_DEFAULT_ARQ="$RAIZ/etc/default/grub"
GRUB_D_DIR="$RAIZ/etc/default/grub.d"
GRUB_NOSSO="$GRUB_D_DIR/99-win11-espera.cfg"
GRUB_CFG="$RAIZ/boot/grub/grub.cfg"
GRUB_BACKUP="$ESTADO_DIR/grub.cfg.antes"

DESLIGADOS=()
MANTIDOS=()

garantir_nao_link() {
    local alvo="$1"
    if [[ -L "$alvo" ]]; then
        echo "Erro: destino e um link simbolico, recusando continuar: $alvo" >&2
        exit 1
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
    tmp="$(mktemp "${pasta}/.win11-inicio.XXXXXX")"
    if ! cat > "$tmp"; then
        rm -f "$tmp"
        exit 1
    fi
    chmod "$modo" "$tmp"
    garantir_nao_link "$destino"
    mv -f "$tmp" "$destino"
}

registrar_servico() {
    local svc="$1"
    garantir_nao_link "$ESTADO_DIR"
    mkdir -p "$ESTADO_DIR"
    chmod 0755 "$ESTADO_DIR"
    if [[ -f "$REG_SERVICOS" && ! -L "$REG_SERVICOS" ]]; then
        if grep -qxF "$svc" "$REG_SERVICOS"; then
            return 0
        fi
        { cat "$REG_SERVICOS"; printf '%s\n' "$svc"; } | gravar_seguro "$REG_SERVICOS" 0644
    else
        printf '%s\n' "$svc" | gravar_seguro "$REG_SERVICOS" 0644
    fi
}

servico_registrado() {
    local svc="$1"
    [[ -f "$REG_SERVICOS" && ! -L "$REG_SERVICOS" ]] && grep -qxF "$svc" "$REG_SERVICOS"
}

desregistrar_servico() {
    local svc="$1"
    [[ -f "$REG_SERVICOS" && ! -L "$REG_SERVICOS" ]] || return 0
    local resto=""
    resto="$(grep -vxF "$svc" "$REG_SERVICOS" || true)"
    if [[ -n "$resto" ]]; then
        printf '%s\n' "$resto" | gravar_seguro "$REG_SERVICOS" 0644
    else
        rm -f -- "$REG_SERVICOS"
    fi
}

servico_esta_enabled() {
    local svc="$1"
    local status=""
    status="$(systemctl is-enabled "$svc" 2>/dev/null || true)"
    [[ "$status" == "enabled" ]]
}

desligar_servico() {
    local svc="$1"
    local so_disable="${2:-0}"
    if ! servico_esta_enabled "$svc"; then
        if servico_registrado "$svc"; then
            MANTIDOS+=("$svc (ja estava desligado por este ajuste)")
        else
            MANTIDOS+=("$svc (nao estava habilitado)")
        fi
        return 0
    fi
    registrar_servico "$svc"
    local ok=1
    if [[ "$so_disable" -eq 1 ]]; then
        systemctl disable "$svc" || ok=0
    else
        systemctl disable --now "$svc" || ok=0
    fi
    if [[ "$ok" -eq 1 ]]; then
        DESLIGADOS+=("$svc")
    else
        echo "Aviso: falha ao desabilitar $svc." >&2
        if servico_esta_enabled "$svc"; then
            desregistrar_servico "$svc"
            MANTIDOS+=("$svc (falha ao desabilitar)")
        else
            # Saiu do inicio, mas nao parou agora: fica registrado para o --desfazer.
            DESLIGADOS+=("$svc (so para no proximo inicio)")
        fi
    fi
}

tem_modem() {
    # Retorna 0 = sem modem confirmado; 1 = ha modem; 2 = erro ao consultar
    if ! command -v mmcli >/dev/null 2>&1; then
        return 2
    fi
    local saida=""
    if ! saida="$(LC_ALL=C mmcli -L 2>/dev/null)"; then
        return 2
    fi
    if grep -q '/Modem/' <<< "$saida"; then
        return 1
    fi
    return 0
}

tem_impressora() {
    # Retorna 0 = sem impressora confirmado; 1 = ha impressora; 2 = erro ao consultar
    if ! command -v lpstat >/dev/null 2>&1; then
        return 2
    fi
    local saida=""
    local rc=0
    saida="$(LC_ALL=C lpstat -v 2>&1)" || rc=$?
    if [[ "$rc" -eq 0 ]]; then
        if grep -q '^device for' <<< "$saida"; then
            return 1
        fi
        return 0
    fi
    if grep -qi 'no destinations' <<< "$saida"; then
        return 0
    fi
    return 2
}

contar_menuentry() {
    local arq="$1"
    local total=0
    total="$(grep -cE '^[[:space:]]*menuentry[[:space:]]' "$arq" 2>/dev/null || true)"
    printf '%s' "${total:-0}"
}

ler_grub_timeout() {
    # Ecoa o numero da ultima atribuicao simples GRUB_TIMEOUT=<n> sem executar os arquivos.
    local valor=""
    local achou=0
    local arq linha cfg
    local arquivos=("$GRUB_DEFAULT_ARQ")
    if [[ -d "$GRUB_D_DIR" && ! -L "$GRUB_D_DIR" ]]; then
        for cfg in "$GRUB_D_DIR"/*.cfg; do
            [[ -e "$cfg" ]] || continue
            [[ "$cfg" == "$GRUB_NOSSO" ]] && continue
            arquivos+=("$cfg")
        done
    fi

    for arq in "${arquivos[@]}"; do
        [[ -f "$arq" && ! -L "$arq" ]] || continue
        [[ -r "$arq" ]] || return 1
        while IFS= read -r linha || [[ -n "$linha" ]]; do
            linha="${linha%$'\r'}"
            if [[ "$linha" =~ ^[[:space:]]*GRUB_TIMEOUT=(-[0-9]+|[0-9]+)[[:space:]]*$ ]] \
                || [[ "$linha" =~ ^[[:space:]]*GRUB_TIMEOUT=\"(-[0-9]+|[0-9]+)\"[[:space:]]*$ ]] \
                || [[ "$linha" =~ ^[[:space:]]*GRUB_TIMEOUT=\'(-[0-9]+|[0-9]+)\'[[:space:]]*$ ]]; then
                valor="${BASH_REMATCH[1]}"
                achou=1
            fi
        done < "$arq" || return 1
    done

    if [[ "$achou" -eq 1 ]]; then
        # Base 10 explicita: "08" nao pode ser lido como octal.
        local sinal=""
        [[ "$valor" == -* ]] && sinal="-"
        printf '%s' "${sinal}$((10#${valor#-}))"
        return 0
    fi
    return 1
}

reverter_grub() {
    local backup="${1:-}"
    local modo="${2:-}"
    local dono="${3:-}"
    local nosso_backup="${4:-}"
    if [[ -n "$nosso_backup" && -f "$nosso_backup" && ! -L "$nosso_backup" ]]; then
        garantir_nao_link "$GRUB_NOSSO"
        if ! gravar_seguro "$GRUB_NOSSO" 0644 < "$nosso_backup"; then
            echo "Erro: nao foi possivel restaurar $GRUB_NOSSO." >&2
        fi
        rm -f -- "$nosso_backup"
    elif [[ -f "$GRUB_NOSSO" && ! -L "$GRUB_NOSSO" ]]; then
        rm -f -- "$GRUB_NOSSO"
    fi
    if [[ -n "$backup" && -f "$backup" && ! -L "$backup" ]]; then
        garantir_nao_link "$GRUB_CFG"
        local pasta
        pasta="$(dirname "$GRUB_CFG")"
        garantir_nao_link "$pasta"
        local tmp
        tmp="$(mktemp "${pasta}/.win11-inicio.XXXXXX")"
        if cp -p -- "$backup" "$tmp"; then
            if [[ "$EUID" -eq 0 && -n "$dono" ]]; then
                chown "$dono" "$tmp"
            fi
            if [[ -n "$modo" ]]; then
                chmod "$modo" "$tmp"
            fi
            garantir_nao_link "$GRUB_CFG"
            mv -f -- "$tmp" "$GRUB_CFG"
        else
            rm -f -- "$tmp"
            echo "Erro: nao foi possivel restaurar $GRUB_CFG." >&2
        fi
        rm -f -- "$backup"
    fi
}

executar_update_grub_seguro() {
    # Retorna: 0 = ok, 1 = falha (revertido), 2 = nao conseguiu copiar grub.cfg (nada alterado)
    local acao="$1"
    local conteudo="${2:-}"

    garantir_nao_link "$GRUB_CFG"
    garantir_nao_link "$ESTADO_DIR"
    mkdir -p "$ESTADO_DIR"
    chmod 0755 "$ESTADO_DIR"
    if [[ "$acao" == "aplicar" ]]; then
        garantir_nao_link "$GRUB_D_DIR"
        mkdir -p "$GRUB_D_DIR"
    fi

    local copia_ok=1
    local grub_backup_tmp=""
    local nosso_backup_tmp=""
    local grub_modo_orig=""
    local grub_dono_orig=""
    local entradas_antes=0
    if [[ -f "$GRUB_CFG" && ! -L "$GRUB_CFG" ]]; then
        grub_modo_orig="$(stat -c '%a' "$GRUB_CFG" 2>/dev/null || true)"
        grub_dono_orig="$(stat -c '%u:%g' "$GRUB_CFG" 2>/dev/null || true)"
        if ! grub_backup_tmp="$(mktemp "${ESTADO_DIR}/.grub.cfg.antes.XXXXXX")"; then
            copia_ok=0
            grub_backup_tmp=""
        elif ! cp -p -- "$GRUB_CFG" "$grub_backup_tmp"; then
            rm -f -- "$grub_backup_tmp"
            grub_backup_tmp=""
            copia_ok=0
        else
            entradas_antes="$(contar_menuentry "$grub_backup_tmp")"
        fi
    fi

    if [[ "$copia_ok" -eq 0 ]]; then
        return 2
    fi

    if [[ "$acao" == "desfazer" && -f "$GRUB_NOSSO" && ! -L "$GRUB_NOSSO" ]]; then
        if ! nosso_backup_tmp="$(mktemp "${ESTADO_DIR}/.grub.nosso.antes.XXXXXX")"; then
            if [[ -n "$grub_backup_tmp" ]]; then
                rm -f -- "$grub_backup_tmp"
            fi
            return 2
        elif ! cp -p -- "$GRUB_NOSSO" "$nosso_backup_tmp"; then
            rm -f -- "$nosso_backup_tmp"
            if [[ -n "$grub_backup_tmp" ]]; then
                rm -f -- "$grub_backup_tmp"
            fi
            return 2
        fi
    fi

    if [[ "$acao" == "aplicar" ]]; then
        printf '%s' "$conteudo" | gravar_seguro "$GRUB_NOSSO" 0644
    else
        rm -f -- "$GRUB_NOSSO"
    fi

    if ! update-grub; then
        reverter_grub "$grub_backup_tmp" "$grub_modo_orig" "$grub_dono_orig" "$nosso_backup_tmp"
        echo "Erro: update-grub falhou. Alteracao no GRUB foi revertida." >&2
        return 1
    fi

    if [[ ! -s "$GRUB_CFG" || -L "$GRUB_CFG" ]]; then
        reverter_grub "$grub_backup_tmp" "$grub_modo_orig" "$grub_dono_orig" "$nosso_backup_tmp"
        echo "Erro: grub.cfg novo esta vazio ou invalido. Alteracao foi revertida." >&2
        return 1
    fi

    local entradas_depois=0
    entradas_depois="$(contar_menuentry "$GRUB_CFG")"
    if [[ "$entradas_depois" -lt 1 || "$entradas_depois" -lt "$entradas_antes" ]]; then
        reverter_grub "$grub_backup_tmp" "$grub_modo_orig" "$grub_dono_orig" "$nosso_backup_tmp"
        echo "Erro: grub.cfg perdeu entradas de menu ($entradas_antes -> $entradas_depois). Alteracao foi revertida." >&2
        return 1
    fi

    if [[ -n "$grub_backup_tmp" ]]; then
        rm -f -- "$grub_backup_tmp"
    fi
    if [[ -n "$nosso_backup_tmp" ]]; then
        rm -f -- "$nosso_backup_tmp"
    fi
    return 0
}

if [[ "$MODO" == "desfazer" ]]; then
    falhou_desfazer=0
    if [[ -f "$REG_SERVICOS" && ! -L "$REG_SERVICOS" ]]; then
        PENDENTES=()
        while IFS= read -r svc; do
            [[ -n "$svc" ]] || continue
            ok=1
            if [[ "$svc" == "NetworkManager-wait-online.service" ]]; then
                systemctl enable "$svc" || ok=0
            else
                systemctl enable --now "$svc" || ok=0
            fi
            if [[ "$ok" -eq 1 ]]; then
                echo "Servico reativado: $svc"
            else
                echo "Aviso: falha ao reativar $svc." >&2
                PENDENTES+=("$svc")
                falhou_desfazer=1
            fi
        done < "$REG_SERVICOS"
        if [[ "${#PENDENTES[@]}" -gt 0 ]]; then
            printf '%s\n' "${PENDENTES[@]}" | gravar_seguro "$REG_SERVICOS" 0644
        else
            rm -f -- "$REG_SERVICOS"
        fi
    else
        echo "Nenhum servico registrado para reativar."
    fi

    if [[ -L "$GRUB_NOSSO" ]]; then
        echo "Erro: destino e um link simbolico, recusando remover: $GRUB_NOSSO" >&2
        falhou_desfazer=1
    elif [[ -f "$GRUB_NOSSO" ]]; then
        if [[ -f "$GRUB_DEFAULT_ARQ" && ! -L "$GRUB_DEFAULT_ARQ" ]] && command -v update-grub >/dev/null 2>&1; then
            rc_grub=0
            executar_update_grub_seguro "desfazer" || rc_grub=$?
            if [[ "$rc_grub" -eq 0 ]]; then
                echo "Configuracao do GRUB removida."
            else
                echo "Aviso: falha ao desfazer configuracao do GRUB." >&2
                falhou_desfazer=1
            fi
        else
            rm -f -- "$GRUB_NOSSO"
            echo "Configuracao do GRUB removida."
        fi
    fi
    if [[ -f "$GRUB_BACKUP" && ! -L "$GRUB_BACKUP" ]]; then
        rm -f -- "$GRUB_BACKUP"
    fi
    if [[ "$falhou_desfazer" -ne 0 ]]; then
        echo "Desfeito parcialmente; verifique os avisos acima." >&2
        exit 1
    fi
    echo "Desfeito."
    exit 0
fi

# --- 1) Servicos ---
if command -v systemctl >/dev/null 2>&1; then
    rc_modem=0
    tem_modem || rc_modem=$?
    case "$rc_modem" in
        0) desligar_servico "ModemManager.service" 0 ;;
        1) MANTIDOS+=("ModemManager.service (modem detectado)") ;;
        *)
            if servico_registrado "ModemManager.service" && ! servico_esta_enabled "ModemManager.service"; then
                MANTIDOS+=("ModemManager.service (ja estava desligado por este ajuste)")
            else
                MANTIDOS+=("ModemManager.service (nao foi possivel consultar com mmcli)")
            fi
            ;;
    esac

    rc_imp=0
    tem_impressora || rc_imp=$?
    case "$rc_imp" in
        0) desligar_servico "cups-browsed.service" 0 ;;
        1) MANTIDOS+=("cups-browsed.service (impressora detectada)") ;;
        *)
            if servico_registrado "cups-browsed.service" && ! servico_esta_enabled "cups-browsed.service"; then
                MANTIDOS+=("cups-browsed.service (ja estava desligado por este ajuste)")
            else
                MANTIDOS+=("cups-browsed.service (nao foi possivel consultar com lpstat)")
            fi
            ;;
    esac

    desligar_servico "NetworkManager-wait-online.service" 1
else
    MANTIDOS+=("servicos (systemctl nao encontrado)")
fi

# --- 2) GRUB ---
if [[ -f "$GRUB_DEFAULT_ARQ" && ! -L "$GRUB_DEFAULT_ARQ" ]] && command -v update-grub >/dev/null 2>&1; then
    GRUB_CONTEUDO=$'GRUB_TIMEOUT=3\nGRUB_RECORDFAIL_TIMEOUT=3\n'
    garantir_nao_link "$GRUB_NOSSO"
    if [[ -f "$GRUB_NOSSO" ]] && printf '%s' "$GRUB_CONTEUDO" | cmp -s -- "$GRUB_NOSSO" -; then
        MANTIDOS+=("GRUB (ja estava aplicado)")
    else
        grub_timeout_atual=""
        if ! grub_timeout_atual="$(ler_grub_timeout)"; then
            MANTIDOS+=("GRUB (nao foi possivel ler GRUB_TIMEOUT atual)")
        elif [[ "$grub_timeout_atual" -ne -1 && "$grub_timeout_atual" -le 3 ]]; then
            MANTIDOS+=("GRUB (espera atual ja e ${grub_timeout_atual} s)")
        else
            rc_grub=0
            executar_update_grub_seguro "aplicar" "$GRUB_CONTEUDO" || rc_grub=$?
            if [[ "$rc_grub" -eq 2 ]]; then
                MANTIDOS+=("GRUB (nao foi possivel copiar grub.cfg)")
            elif [[ "$rc_grub" -ne 0 ]]; then
                exit 1
            else
                DESLIGADOS+=("espera do GRUB reduzida para 3 s")
            fi
        fi
    fi
else
    MANTIDOS+=("GRUB (sem /etc/default/grub ou update-grub)")
fi

echo "Resumo:"
if [[ "${#DESLIGADOS[@]}" -gt 0 ]]; then
    echo "  Desligados/ajustados:"
    for item in "${DESLIGADOS[@]}"; do
        echo "    - $item"
    done
else
    echo "  Nenhum servico ou ajuste novo foi aplicado."
fi

if [[ "${#MANTIDOS[@]}" -gt 0 ]]; then
    echo "  Mantidos:"
    for item in "${MANTIDOS[@]}"; do
        echo "    - $item"
    done
fi

echo "Para desfazer: sudo bash otimizar/otimizar-inicio.sh --desfazer"
