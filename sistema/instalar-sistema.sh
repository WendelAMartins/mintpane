#!/usr/bin/env bash
# Instala as telas do sistema (Plymouth + Slick Greeter / light-locker).
# Uso: sudo bash sistema/instalar-sistema.sh
#
# Regras respeitadas:
# - Nao toca em /etc/default/grub nem roda update-grub.
# - Nao altera login automatico nem senhas.
# - Guarda o primeiro backup em /var/backups/win11-visual/original (nunca sobrescrito)
#   e reverte em caso de falha ou sinal (ERR/INT/TERM/HUP).

set -Eeuo pipefail

# --- Validacoes iniciais ---
if [[ "${EUID}" -ne 0 ]]; then
    echo "Erro: execute com sudo (ex.: sudo bash $0)." >&2
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLYMOUTH_SRC="${SCRIPT_DIR}/plymouth/win11"
GREETER_SRC="${SCRIPT_DIR}/slick-greeter.conf"
GERADOR_SRC="${SCRIPT_DIR}/gerar_imagens.py"

# Descobre a pasta pessoal do usuario real que chamou sudo
TARGET_USER="${SUDO_USER:-}"
if [[ -n "${TARGET_USER}" ]]; then
    USER_HOME="$(getent passwd "${TARGET_USER}" | cut -d: -f6)"
else
    USER_HOME="${HOME}"
fi

# As origens ficam em pastas que o usuario altera: quem le e o proprio usuario, nunca
# o administrador. Assim um link trocado nao expoe nem altera arquivo do sistema.
como_usuario() {
    if [[ -n "${TARGET_USER}" && "${TARGET_USER}" != root ]]; then
        runuser -u "${TARGET_USER}" -- "$@"
    else
        "$@"
    fi
}
copiar_arquivo() {   # origem destino
    rm -f -- "$2"
    como_usuario cat -- "$1" > "$2"
    chown root:root "$2"
    chmod 644 "$2"
}
copiar_pasta() {     # origem destino (destino recem-criado)
    como_usuario tar -C "$1" -cf - . | tar -C "$2" --no-same-owner --no-same-permissions -xf -
}

# Origens do tema, icones e papel de parede (podem ser sobrescritas por env)
THEME_SRC="${WIN11_THEME_SRC:-}"
ICONS_SRC="${WIN11_ICONS_SRC:-}"
WALLPAPER_SRC="${WIN11_WALLPAPER_SRC:-}"

# Busca padrao dentro da pasta pessoal do usuario
if [[ -z "${THEME_SRC}" ]]; then
    for cand in "${USER_HOME}/.themes/Win11-Light" "${USER_HOME}/.local/share/themes/Win11-Light"; do
        if [[ -d "${cand}" ]]; then THEME_SRC="${cand}"; break; fi
    done
fi
if [[ -z "${ICONS_SRC}" ]]; then
    for cand in "${USER_HOME}/.icons/Win11" "${USER_HOME}/.local/share/icons/Win11"; do
        if [[ -d "${cand}" ]]; then ICONS_SRC="${cand}"; break; fi
    done
fi
if [[ -z "${WALLPAPER_SRC}" ]]; then
    for cand in \
        "${USER_HOME}/.local/share/backgrounds/win11-bloom-light.jpg" \
        "${USER_HOME}/Imagens/win11-bloom-light.jpg" \
        "${USER_HOME}/Pictures/win11-bloom-light.jpg" \
        "${SCRIPT_DIR}/wallpaper.jpg"; do
        if [[ -f "${cand}" ]]; then WALLPAPER_SRC="${cand}"; break; fi
    done
fi

# Confere arquivos obrigatorios do pacote
for f in "${PLYMOUTH_SRC}/win11.plymouth" "${PLYMOUTH_SRC}/win11.script" "${GREETER_SRC}"; do
    if [[ ! -f "${f}" ]]; then
        echo "Erro: arquivo obrigatorio nao encontrado: ${f}" >&2
        exit 1
    fi
done

# Gera os PNGs se ainda nao existirem
if [[ ! -f "${PLYMOUTH_SRC}/logo.png" || ! -f "${PLYMOUTH_SRC}/dot.png" \
   || ! -f "${PLYMOUTH_SRC}/iniciando.png" || ! -f "${PLYMOUTH_SRC}/desligando.png" \
   || ! -f "${PLYMOUTH_SRC}/box.png" || ! -f "${PLYMOUTH_SRC}/bullet.png" ]]; then
    if [[ -f "${GERADOR_SRC}" ]] && command -v python3 >/dev/null 2>&1; then
        echo "Gerando imagens PNG do Plymouth com gerar_imagens.py..."
        como_usuario python3 "${GERADOR_SRC}"
    else
        echo "Erro: imagens PNG do Plymouth ausentes e gerar_imagens.py/python3 indisponivel." >&2
        exit 1
    fi
fi

# Confere origens de tema, icones e papel de parede
if [[ -z "${THEME_SRC}" || ! -d "${THEME_SRC}" ]]; then
    echo "Erro: tema Win11-Light nao encontrado. Defina WIN11_THEME_SRC=/caminho/Win11-Light." >&2
    exit 1
fi
if [[ -z "${ICONS_SRC}" || ! -d "${ICONS_SRC}" ]]; then
    echo "Erro: icones Win11 nao encontrados (passo 0 do README). Defina WIN11_ICONS_SRC=/caminho/Win11." >&2
    exit 1
fi
if [[ -z "${WALLPAPER_SRC}" || ! -f "${WALLPAPER_SRC}" ]]; then
    echo "Erro: papel de parede nao encontrado (~/.local/share/backgrounds/win11-bloom-light.jpg). Defina WIN11_WALLPAPER_SRC=/caminho/imagem.jpg." >&2
    exit 1
fi

for cmd in update-alternatives update-initramfs; do
    if ! command -v "${cmd}" >/dev/null 2>&1; then
        echo "Erro: comando obrigatorio ausente: ${cmd}" >&2
        exit 1
    fi
done

# --- Rollback automatico em caso de erro ou sinal (ERR/INT/TERM/HUP) ---
ALTERADO=0
ROLLBACK_EM_ANDAMENTO=0
BACKUP_DIR=""
IS_ORIGINAL=0
rollback() {
    local code="${1:-$?}"
    if [[ "${ROLLBACK_EM_ANDAMENTO}" -eq 1 ]]; then
        exit "${code}"
    fi
    ROLLBACK_EM_ANDAMENTO=1
    trap - ERR INT TERM HUP
    if [[ "${ALTERADO}" -eq 1 ]]; then
        echo "" >&2
        echo "Erro ou interrupcao detectada (codigo ${code}). Revertendo alteracoes a partir de ${BACKUP_DIR}..." >&2
        if ! bash "${DESFAZER}" "${BACKUP_DIR}"; then
            echo "AVISO CRITICO: o rollback falhou! Verifique manualmente e rode:" >&2
            echo "  sudo bash ${DESFAZER} ${BACKUP_DIR}" >&2
        fi
    elif [[ -n "${BACKUP_DIR}" && "${IS_ORIGINAL}" -eq 1 && ! -f "${BACKUP_DIR}/completo" ]]; then
        rm -rf "${BACKUP_DIR}"
    fi
    exit "${code}"
}
trap 'rollback $?' ERR
trap 'rollback 130' INT
trap 'rollback 143' TERM
trap 'rollback 129' HUP

# --- Backup: primeira copia fica como "original" e nunca e sobrescrita ---
BACKUP_ROOT="/var/backups/win11-visual"
ORIGINAL_DIR="${BACKUP_ROOT}/original"
STAMP="$(date +%Y-%m-%d_%H-%M-%S)"
mkdir -p "${BACKUP_ROOT}"
chmod 700 "${BACKUP_ROOT}"
# Copia protegida: desfazer nao depende de um arquivo que outro programa possa alterar
DESFAZER="${BACKUP_ROOT}/desfazer-sistema.sh"
install -m 700 -o root -g root "${SCRIPT_DIR}/desfazer-sistema.sh" "${DESFAZER}"

if [[ ! -d "${ORIGINAL_DIR}" ]]; then
    BACKUP_DIR="${ORIGINAL_DIR}"
    IS_ORIGINAL=1
elif [[ ! -f "${ORIGINAL_DIR}/completo" ]]; then
    echo "Backup 'original' incompleto (sem marcador 'completo', interrompido antes de alterar o sistema). Recriando do zero: ${ORIGINAL_DIR}"
    rm -rf "${ORIGINAL_DIR}"
    BACKUP_DIR="${ORIGINAL_DIR}"
    IS_ORIGINAL=1
else
    BACKUP_DIR="${BACKUP_ROOT}/${STAMP}"
    IS_ORIGINAL=0
    echo "Backup 'original' ja existe e sera preservado: ${ORIGINAL_DIR}"
fi

mkdir -p "${BACKUP_DIR}/files"
chmod 700 "${BACKUP_DIR}"

MANIFEST="${BACKUP_DIR}/manifest.txt"
: > "${MANIFEST}"

save_target() {
    local target="$1"
    local tag="$2"
    if [[ -e "${target}" || -L "${target}" ]]; then
        cp -a --parents "${target}" "${BACKUP_DIR}/files"
        if [[ ! -e "${BACKUP_DIR}/files${target}" && ! -L "${BACKUP_DIR}/files${target}" ]]; then
            echo "Erro: copia de backup nao encontrada para ${target}" >&2
            exit 1
        fi
        echo "${tag}:EXISTS:${target}" >> "${MANIFEST}"
    else
        echo "${tag}:ABSENT:${target}" >> "${MANIFEST}"
    fi
}

echo "Criando backup em: ${BACKUP_DIR}"

save_target "/etc/lightdm/slick-greeter.conf" "GREETER"
save_target "/usr/share/plymouth/themes/win11" "PLYMOUTH_DIR"
save_target "/usr/share/themes/Win11-Light" "THEME_DIR"
save_target "/usr/share/icons/Win11" "ICONS_DIR"
save_target "/usr/share/backgrounds/win11" "WALLPAPER_DIR"

OLD_PLYMOUTH=""
OLD_PLYMOUTH_STATUS=""
if OLD_PLYMOUTH_QUERY="$(LC_ALL=C update-alternatives --query default.plymouth 2>/dev/null)"; then
    OLD_PLYMOUTH="$(printf '%s\n' "${OLD_PLYMOUTH_QUERY}" | awk '/^Value:/{print $2}')"
    OLD_PLYMOUTH_STATUS="$(printf '%s\n' "${OLD_PLYMOUTH_QUERY}" | awk '/^Status:/{print $2}')"
fi
if [[ -n "${OLD_PLYMOUTH}" ]]; then
    echo "PLYMOUTH_ALT:SET:${OLD_PLYMOUTH}" >> "${MANIFEST}"
else
    echo "PLYMOUTH_ALT:NONE:" >> "${MANIFEST}"
fi
if [[ -n "${OLD_PLYMOUTH_STATUS}" ]]; then
    echo "PLYMOUTH_STATUS:${OLD_PLYMOUTH_STATUS}:" >> "${MANIFEST}"
fi

# Marcador exigido pelo desfazer-sistema.sh para aceitar o backup como valido
# (nada do sistema e alterado antes deste ponto)
touch "${BACKUP_DIR}/completo"

# --- Instalacao ---
ALTERADO=1

echo "[1/6] Instalando tema Plymouth em /usr/share/plymouth/themes/win11 ..."
rm -rf /usr/share/plymouth/themes/win11
install -d -m 755 -o root -g root /usr/share/plymouth/themes/win11
for f in win11.plymouth win11.script logo.png dot.png iniciando.png desligando.png box.png bullet.png; do
    copiar_arquivo "${PLYMOUTH_SRC}/${f}" "/usr/share/plymouth/themes/win11/${f}"
done

echo "[2/6] Copiando tema Win11-Light para /usr/share/themes/Win11-Light ..."
rm -rf /usr/share/themes/Win11-Light
install -d -m 755 -o root -g root /usr/share/themes/Win11-Light
copiar_pasta "${THEME_SRC}" /usr/share/themes/Win11-Light
chown -R root:root /usr/share/themes/Win11-Light
chmod -R a+rX /usr/share/themes/Win11-Light

echo "[3/6] Copiando icones Win11 para /usr/share/icons/Win11 ..."
rm -rf /usr/share/icons/Win11
install -d -m 755 -o root -g root /usr/share/icons/Win11
copiar_pasta "${ICONS_SRC}" /usr/share/icons/Win11
rm -f /usr/share/icons/Win11/icon-theme.cache /usr/share/icons/Win11/.icon-theme.cache

# Converte link absoluto preferences/22 para link relativo no destino
PREF22="/usr/share/icons/Win11/preferences/22"
if [[ -L "${PREF22}" ]]; then
    LINK_TARGET="$(readlink "${PREF22}")"
    if [[ "${LINK_TARGET}" == /* ]]; then
        MAPPED_TARGET="${LINK_TARGET}"
        if [[ "${MAPPED_TARGET}" == "${ICONS_SRC}/"* ]]; then
            MAPPED_TARGET="/usr/share/icons/Win11/${MAPPED_TARGET#"${ICONS_SRC}/"}"
        fi
        if command -v realpath >/dev/null 2>&1; then
            REL_TARGET="$(realpath -m --relative-to="$(dirname "${PREF22}")" "${MAPPED_TARGET}")"
            ln -sfn "${REL_TARGET}" "${PREF22}"
        elif command -v python3 >/dev/null 2>&1; then
            REL_TARGET="$(python3 -c 'import os,sys; print(os.path.relpath(sys.argv[1], sys.argv[2]))' "${MAPPED_TARGET}" "$(dirname "${PREF22}")")"
            ln -sfn "${REL_TARGET}" "${PREF22}"
        fi
    fi
fi

# Garante que index.theme no destino tambem herde Adwaita e Mint-Y
INDEX_THEME="/usr/share/icons/Win11/index.theme"
if [[ -f "${INDEX_THEME}" && ! -L "${INDEX_THEME}" ]] && command -v python3 >/dev/null 2>&1; then
    python3 - "${INDEX_THEME}" <<'PYEOF'
import sys
from pathlib import Path

path = Path(sys.argv[1])
text = path.read_text(encoding="utf-8")
lines = text.splitlines()
found = False
for i, line in enumerate(lines):
    if line.startswith("Inherits="):
        items = [x.strip() for x in line.split("=", 1)[1].split(",") if x.strip()]
        for extra in ("Adwaita", "Mint-Y"):
            if extra not in items:
                items.append(extra)
        lines[i] = "Inherits=" + ",".join(items)
        found = True
        break
if not found:
    out = []
    inserted = False
    for line in lines:
        out.append(line)
        if not inserted and line.strip() == "[Icon Theme]":
            out.append("Inherits=Adwaita,Mint-Y,hicolor")
            inserted = True
    if not inserted:
        out.append("Inherits=Adwaita,Mint-Y,hicolor")
    lines = out
path.write_text("\n".join(lines) + "\n", encoding="utf-8")
PYEOF
fi

chown -R root:root /usr/share/icons/Win11
chmod -R a+rX /usr/share/icons/Win11
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f /usr/share/icons/Win11 >/dev/null 2>&1 || true
fi

echo "[4/6] Copiando papel de parede para /usr/share/backgrounds/win11/wallpaper.jpg ..."
rm -rf /usr/share/backgrounds/win11
install -d -m 755 -o root -g root /usr/share/backgrounds/win11
copiar_arquivo "${WALLPAPER_SRC}" /usr/share/backgrounds/win11/wallpaper.jpg

echo "[5/6] Instalando /etc/lightdm/slick-greeter.conf ..."
copiar_arquivo "${GREETER_SRC}" /etc/lightdm/slick-greeter.conf

echo "[6/6] Registrando Plymouth e atualizando initramfs ..."
LC_ALL=C update-alternatives --install \
    /usr/share/plymouth/themes/default.plymouth \
    default.plymouth \
    /usr/share/plymouth/themes/win11/win11.plymouth \
    200
LC_ALL=C update-alternatives --set \
    default.plymouth \
    /usr/share/plymouth/themes/win11/win11.plymouth
update-initramfs -u

# Marca ultimo backup concluido (original nunca e sobrescrito)
printf '%s\n' "${BACKUP_DIR}" > "${BACKUP_ROOT}/ultimo"
trap - ERR INT TERM HUP

echo ""
echo "Instalacao concluida com sucesso."
echo "Resumo do que foi feito:"
echo "  - Backup original: ${ORIGINAL_DIR}"
echo "  - Backup desta execucao: ${BACKUP_DIR}"
echo "  - Plymouth: /usr/share/plymouth/themes/win11 (ativo via update-alternatives)"
echo "  - Initramfs: atualizado com update-initramfs -u"
echo "  - Tema GTK: /usr/share/themes/Win11-Light"
echo "  - Icones: /usr/share/icons/Win11"
echo "  - Papel de parede: /usr/share/backgrounds/win11/wallpaper.jpg"
echo "  - Login/Bloqueio (slick-greeter + light-locker): /etc/lightdm/slick-greeter.conf"
echo "  - /etc/default/grub, login automatico e senhas NAO foram alterados."
echo "  - Para desfazer: sudo bash ${DESFAZER}"
