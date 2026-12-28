#!/usr/bin/env bash
# Restaura exatamente o estado original salvo pelo instalar-sistema.sh.
# Uso: sudo bash sistema/desfazer-sistema.sh [caminho_do_backup]

set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
    echo "Erro: execute com sudo (ex.: sudo bash $0)." >&2
    exit 1
fi

BACKUP_ROOT="/var/backups/win11-visual"
WIN11_PLYMOUTH="/usr/share/plymouth/themes/win11/win11.plymouth"
BACKUP_DIR="${1:-${BACKUP_ROOT}/original}"

if [[ -z "${BACKUP_DIR}" || ! -d "${BACKUP_DIR}" ]]; then
    echo "Erro: backup nao encontrado em ${BACKUP_DIR}." >&2
    exit 1
fi

# So backups feitos pelo instalador, na pasta que so o administrador altera
BACKUP_DIR="$(realpath -e -- "${BACKUP_DIR}")"
if [[ "${BACKUP_DIR}" != "${BACKUP_ROOT}/"* || "$(stat -c %u "${BACKUP_DIR}")" != 0 ]]; then
    echo "Erro: o backup precisa estar em ${BACKUP_ROOT}." >&2
    exit 1
fi

if [[ ! -f "${BACKUP_DIR}/completo" ]]; then
    echo "Erro: backup incompleto (marcador 'completo' ausente): ${BACKUP_DIR}" >&2
    exit 1
fi

MANIFEST="${BACKUP_DIR}/manifest.txt"
if [[ ! -f "${MANIFEST}" ]]; then
    echo "Erro: manifesto nao encontrado: ${MANIFEST}" >&2
    exit 1
fi

echo "Restaurando backup: ${BACKUP_DIR}"

OLD_PLYMOUTH=""
OLD_PLYMOUTH_STATUS=""
while IFS=: read -r tag state path; do
    case "${tag}" in
        GREETER|PLYMOUTH_DIR|THEME_DIR|ICONS_DIR|WALLPAPER_DIR)
            case "${path}" in
                /etc/lightdm/slick-greeter.conf|/usr/share/plymouth/themes/win11|/usr/share/themes/Win11-Light|/usr/share/icons/Win11|/usr/share/backgrounds/win11) ;;
                *)
                    echo "Aviso: caminho inesperado no manifesto, ignorando: '${path}'" >&2
                    continue
                    ;;
            esac
            if [[ "${state}" == "EXISTS" ]]; then
                SRC="${BACKUP_DIR}/files${path}"
                if [[ ! -e "${SRC}" && ! -L "${SRC}" ]]; then
                    echo "Erro: copia de backup ausente para ${path} (${SRC}); mantendo destino atual." >&2
                    exit 1
                fi
                echo "  restaurando ${path} ..."
                rm -rf "${path}"
                mkdir -p "$(dirname "${path}")"
                cp -a "${SRC}" "${path}"
            elif [[ "${state}" == "ABSENT" ]]; then
                echo "  removendo ${path} (nao existia antes) ..."
                rm -rf "${path}"
            fi
            ;;
        PLYMOUTH_ALT)
            if [[ "${state}" == "SET" ]]; then
                OLD_PLYMOUTH="${path}"
            fi
            ;;
        PLYMOUTH_STATUS)
            OLD_PLYMOUTH_STATUS="${state}"
            ;;
    esac
done < "${MANIFEST}"

if command -v update-alternatives >/dev/null 2>&1; then
    echo "  restaurando alternativa default.plymouth ..."
    if [[ "${OLD_PLYMOUTH}" == "${WIN11_PLYMOUTH}" && -f "${WIN11_PLYMOUTH}" ]]; then
        LC_ALL=C update-alternatives --install \
            /usr/share/plymouth/themes/default.plymouth \
            default.plymouth \
            "${WIN11_PLYMOUTH}" \
            200
        if [[ "${OLD_PLYMOUTH_STATUS}" == "auto" ]]; then
            LC_ALL=C update-alternatives --auto default.plymouth >/dev/null 2>&1 || true
        else
            LC_ALL=C update-alternatives --set default.plymouth "${WIN11_PLYMOUTH}"
        fi
    else
        LC_ALL=C update-alternatives --remove default.plymouth "${WIN11_PLYMOUTH}" >/dev/null 2>&1 || true

        if [[ "${OLD_PLYMOUTH_STATUS}" == "auto" ]]; then
            LC_ALL=C update-alternatives --auto default.plymouth >/dev/null 2>&1 || true
        elif [[ -n "${OLD_PLYMOUTH}" && "${OLD_PLYMOUTH}" != "${WIN11_PLYMOUTH}" && -f "${OLD_PLYMOUTH}" ]]; then
            LC_ALL=C update-alternatives --set default.plymouth "${OLD_PLYMOUTH}"
        else
            LC_ALL=C update-alternatives --auto default.plymouth >/dev/null 2>&1 || true
        fi
    fi
fi

if command -v update-initramfs >/dev/null 2>&1; then
    echo "  atualizando initramfs ..."
    update-initramfs -u
fi

echo ""
echo "Restauracao concluida a partir de: ${BACKUP_DIR}"
echo "  - /etc/default/grub, login automatico e senhas NAO foram alterados."
