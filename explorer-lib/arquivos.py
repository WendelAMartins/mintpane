"""Operações de arquivos para o Explorador (sem Gtk, seguro para threads)."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime
import errno
import os
import secrets
import threading
import time
from typing import Callable

from gi.repository import GLib, Gio

# Constantes
LOTE_TAMANHO = 100
LIMITE_PESQUISA = 2000
MAX_DESFAZER = 10
INTERVALO_PROGRESSO = 0.2  # 5 avisos/s
BUFFER_COPIA = 256 * 1024  # 256 KB
PREFIXO_TEMP = ".~copiando-"

ERRO_LIXEIRA_NAO_SUPORTADA = (
    "A Lixeira não é suportada neste disco. Deseja excluir permanentemente?"
)

ATRIBUTOS_LISTAR = ",".join([
    "standard::name",
    "standard::display-name",
    "standard::type",
    "standard::size",
    "standard::icon",
    "standard::is-hidden",
    "standard::is-backup",
    "standard::is-symlink",
    "standard::symlink-target",
    "standard::content-type",
    "standard::fast-content-type",
    "standard::target-uri",
    "time::modified",
    "time::modified-usec",
    "thumbnail::path",
    "access::can-read",
    "access::can-write",
    "access::can-delete",
    "access::can-trash",
    "trash::orig-path",
    "trash::deletion-date",
    "unix::uid",
    "unix::gid",
    "unix::mode",
    "owner::user",
    "owner::group",
    "id::filesystem",
])

ATRIBUTOS_MIN = ",".join([
    "standard::name",
    "standard::display-name",
    "standard::type",
    "standard::size",
    "standard::is-symlink",
    "standard::symlink-target",
    "standard::is-hidden",
    "standard::is-backup",
    "time::modified",
    "time::modified-usec",
    "id::filesystem",
    "trash::orig-path",
    "unix::mode",
])

_TIPOS_EXTENSAO = {
    # Imagens
    ".jpg": "Arquivo JPG",
    ".jpeg": "Arquivo JPG",
    ".png": "Arquivo PNG",
    ".gif": "Arquivo GIF",
    ".bmp": "Arquivo BMP",
    ".webp": "Arquivo WEBP",
    ".svg": "Arquivo SVG",
    ".ico": "Arquivo ICO",
    ".tif": "Arquivo TIFF",
    ".tiff": "Arquivo TIFF",
    ".heic": "Arquivo HEIC",
    # Documentos
    ".doc": "Documento do Word",
    ".docx": "Documento do Word",
    ".docm": "Documento do Word",
    ".rtf": "Documento Rich Text",
    ".odt": "Documento de texto OpenDocument",
    ".xls": "Planilha do Excel",
    ".xlsx": "Planilha do Excel",
    ".xlsm": "Planilha do Excel",
    ".ods": "Planilha OpenDocument",
    ".csv": "Arquivo de valores separados por vírgula",
    ".ppt": "Apresentação do PowerPoint",
    ".pptx": "Apresentação do PowerPoint",
    ".odp": "Apresentação OpenDocument",
    ".txt": "Documento de Texto",
    ".log": "Documento de Texto",
    ".md": "Documento de Texto",
    ".pdf": "Arquivo PDF",
    # Compactados
    ".zip": "Pasta compactada",
    ".rar": "Pasta compactada",
    ".7z": "Pasta compactada",
    ".tar": "Pasta compactada",
    ".gz": "Pasta compactada",
    ".bz2": "Pasta compactada",
    ".xz": "Pasta compactada",
    ".tgz": "Pasta compactada",
    ".tbz2": "Pasta compactada",
    ".txz": "Pasta compactada",
    ".zst": "Pasta compactada",
    # Executáveis / pacotes
    ".exe": "Aplicativo",
    ".msi": "Pacote de instalação",
    ".appimage": "Aplicativo",
    ".deb": "Pacote de instalação",
    ".run": "Aplicativo",
    ".bin": "Aplicativo",
    ".sh": "Script de Shell",
    ".desktop": "Atalho",
    # Áudio
    ".mp3": "Arquivo MP3",
    ".wav": "Arquivo WAV",
    ".flac": "Arquivo FLAC",
    ".ogg": "Arquivo OGG",
    ".opus": "Arquivo OPUS",
    ".m4a": "Arquivo M4A",
    ".aac": "Arquivo AAC",
    ".wma": "Arquivo WMA",
    # Vídeo
    ".mp4": "Arquivo MP4",
    ".m4v": "Arquivo MP4",
    ".mkv": "Arquivo MKV",
    ".avi": "Arquivo AVI",
    ".mov": "Arquivo MOV",
    ".wmv": "Arquivo WMV",
    ".webm": "Arquivo WEBM",
    ".flv": "Arquivo FLV",
    # Código / web / dados
    ".html": "Documento HTML",
    ".htm": "Documento HTML",
    ".css": "Arquivo CSS",
    ".js": "Arquivo JavaScript",
    ".json": "Arquivo JSON",
    ".xml": "Documento XML",
    ".py": "Arquivo Python",
    ".c": "Arquivo C",
    ".h": "Arquivo de cabeçalho C",
    ".cpp": "Arquivo C++",
    ".iso": "Arquivo de Imagem de Disco",
}

_lock_desfazer = threading.Lock()
_pilha_desfazer: deque[dict] = deque(maxlen=MAX_DESFAZER)


# ---------------------------------------------------------------------------
# Formatação e modelo de item
# ---------------------------------------------------------------------------

def tamanho_txt(b: int | float | None) -> str:
    """Formata bytes no padrão do Windows (base 1024, vírgula decimal)."""
    if b is None or b < 0:
        b = 0
    un = "bytes"
    for un in ("bytes", "KB", "MB", "GB", "TB"):
        if b < 1024 or un == "TB":
            break
        b /= 1024
    casas = 0 if un == "bytes" or b >= 100 else (1 if b >= 10 else 2)
    return f"{b:.{casas}f}".replace(".", ",") + " " + un


def data_txt(gio_info: Gio.FileInfo | None) -> str:
    """Formata data de modificação de um Gio.FileInfo como 'DD/MM/AAAA HH:MM'."""
    if gio_info is None:
        return ""
    try:
        dt = gio_info.get_modification_date_time()
        if dt is not None:
            local = dt.to_local()
            if local is not None:
                return local.format("%d/%m/%Y %H:%M") or ""
    except (AttributeError, TypeError):
        pass
    try:
        ts = gio_info.get_attribute_uint64("time::modified")
        if ts:
            return datetime.fromtimestamp(ts).strftime("%d/%m/%Y %H:%M")
    except (AttributeError, OSError, OverflowError, ValueError):
        pass
    return ""


def _tipo_arquivo(info: Gio.FileInfo, nome: str, pasta: bool) -> str:
    """Retorna descrição de tipo no padrão do Windows 11."""
    if pasta:
        return "Pasta de arquivos"
    if info.get_is_symlink():
        # Mantém tipo pela extensão se houver; senão indica atalho
        pass

    ext = _extensao_arquivo(nome).lower()
    if ext in _TIPOS_EXTENSAO:
        return _TIPOS_EXTENSAO[ext]

    content_type = (
        info.get_attribute_string("standard::content-type")
        or info.get_attribute_string("standard::fast-content-type")
        or ""
    )
    if content_type in ("inode/directory",):
        return "Pasta de arquivos"
    if content_type in ("application/x-executable", "application/x-pie-executable"):
        return "Aplicativo"
    if content_type == "application/x-desktop":
        return "Atalho"
    if content_type == "application/pdf":
        return "Arquivo PDF"
    if content_type in ("application/zip", "application/x-tar", "application/x-7z-compressed", "application/x-rar"):
        return "Pasta compactada"
    if content_type.startswith("text/plain"):
        return "Documento de Texto"

    if ext:
        return f"Arquivo {ext[1:].upper()}"
    if info.get_is_symlink():
        return "Atalho"
    return "Arquivo"


def _extensao_arquivo(nome: str) -> str:
    """Extrai extensão ignorando ponto inicial de arquivos ocultos (ex.: '.bashrc')."""
    if not nome or nome in (".", ".."):
        return ""
    base = nome[1:] if nome.startswith(".") else nome
    idx = base.rfind(".")
    if idx <= 0:
        return ""
    return base[idx:]


def _separar_nome_ext(nome: str, pasta: bool = False) -> tuple[str, str]:
    """Separa (radical, extensao) preservando arquivos ocultos e pastas."""
    if pasta:
        return nome, ""
    ext = _extensao_arquivo(nome)
    if not ext:
        return nome, ""
    return nome[: -len(ext)], ext


@dataclass(slots=True)
class Item:
    nome: str
    gfile: Gio.File
    info: Gio.FileInfo
    pasta: bool
    oculto: bool
    tamanho: int
    modificado: int
    tipo_txt: str
    icone: Gio.Icon
    alvo_uri: str


def _item_de_info(gfile: Gio.File, info: Gio.FileInfo) -> Item:
    nome = info.get_display_name() or info.get_name() or gfile.get_basename() or ""
    ftype = info.get_file_type()
    pasta = ftype == Gio.FileType.DIRECTORY
    is_hidden = bool(info.get_is_hidden() or info.get_is_backup())
    nome_raw = info.get_name() or nome
    oculto = is_hidden or (nome_raw.startswith(".") and not gfile.get_uri().startswith("trash:///"))
    tamanho = 0 if pasta else int(info.get_size() or 0)
    try:
        modificado = int(info.get_attribute_uint64("time::modified") or 0)
    except (AttributeError, TypeError, ValueError):
        modificado = 0
    icone = info.get_icon()
    if icone is None:
        icone = Gio.ThemedIcon.new("folder" if pasta else "text-x-generic")
    alvo_uri = info.get_attribute_string("standard::target-uri") or ""
    tipo = _tipo_arquivo(info, nome, pasta)
    return Item(
        nome=nome,
        gfile=gfile,
        info=info,
        pasta=pasta,
        oculto=oculto,
        tamanho=tamanho,
        modificado=modificado,
        tipo_txt=tipo,
        icone=icone,
        alvo_uri=alvo_uri,
    )


# ---------------------------------------------------------------------------
# Utilitários internos
# ---------------------------------------------------------------------------

def _chamar_ui(func: Callable, *args) -> None:
    """Executa callback na thread principal do GLib/GTK garantindo retorno False."""
    if func is None:
        return

    def _run():
        func(*args)
        return False

    GLib.idle_add(_run)


def _eh_cancelado(erro: GLib.Error) -> bool:
    return erro.matches(Gio.io_error_quark(), Gio.IOErrorEnum.CANCELLED)


def _msg_erro(erro: Exception, contexto_pasta: bool = False) -> str:
    """Converte erros técnicos do GIO/OS em mensagens simples em português."""
    if isinstance(erro, GLib.Error):
        if erro.matches(Gio.io_error_quark(), Gio.IOErrorEnum.PERMISSION_DENIED):
            if contexto_pasta:
                return "Você não tem permissão para acessar esta pasta."
            return "Permissão negada."
        if erro.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_FOUND):
            return "O arquivo ou pasta não foi encontrado."
        if erro.matches(Gio.io_error_quark(), Gio.IOErrorEnum.EXISTS):
            return "Já existe um item com este nome."
        if erro.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NO_SPACE):
            return "Não há espaço suficiente no disco."
        if erro.matches(Gio.io_error_quark(), Gio.IOErrorEnum.READ_ONLY):
            return "O local é somente leitura."
        if erro.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_SUPPORTED):
            return "Esta operação não é suportada neste local."
        if erro.matches(Gio.io_error_quark(), Gio.IOErrorEnum.INVALID_FILENAME):
            return "Nome de arquivo inválido."
        if erro.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_EMPTY):
            return "A pasta não está vazia."
        if erro.matches(Gio.io_error_quark(), Gio.IOErrorEnum.FILENAME_TOO_LONG):
            return "O nome do arquivo é longo demais."
        if erro.matches(Gio.io_error_quark(), Gio.IOErrorEnum.IS_DIRECTORY):
            return "O destino é uma pasta."
        if erro.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_DIRECTORY):
            return "O caminho não é uma pasta."
        return erro.message or "Erro desconhecido."
    if isinstance(erro, PermissionError):
        if contexto_pasta:
            return "Você não tem permissão para acessar esta pasta."
        return "Permissão negada."
    if isinstance(erro, FileNotFoundError):
        return "O arquivo ou pasta não foi encontrado."
    if isinstance(erro, FileExistsError):
        return "Já existe um item com este nome."
    return str(erro) or "Erro desconhecido."


def _existe(gfile: Gio.File, cancel: Gio.Cancellable | None = None) -> bool:
    try:
        gfile.query_info("standard::type", Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS, cancel)
        return True
    except GLib.Error as e:
        if e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_FOUND):
            return False
        raise


def _fsync_local(gfile: Gio.File) -> None:
    """Força escrita física (fsync) de um arquivo local antes de renomear/apagar origem."""
    path = gfile.get_path()
    if not path:
        return
    try:
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError as e:
        if e.errno not in (errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EROFS):
            raise


def _eh_erro_temporario(erro: Exception) -> bool:
    """Retorna True para erros possivelmente temporários (rede, ocupado, cancelado etc.)."""
    if isinstance(erro, GLib.Error):
        quark = Gio.io_error_quark()
        codigos = (
            Gio.IOErrorEnum.BUSY,
            Gio.IOErrorEnum.TIMED_OUT,
            Gio.IOErrorEnum.WOULD_BLOCK,
            Gio.IOErrorEnum.CANCELLED,
            Gio.IOErrorEnum.FAILED,
            Gio.IOErrorEnum.HOST_NOT_FOUND,
            Gio.IOErrorEnum.HOST_UNREACHABLE,
            Gio.IOErrorEnum.NETWORK_UNREACHABLE,
            Gio.IOErrorEnum.CONNECTION_CLOSED,
            Gio.IOErrorEnum.NOT_MOUNTED,
            Gio.IOErrorEnum.NOT_INITIALIZED,
            Gio.IOErrorEnum.PENDING,
        )
        return any(erro.matches(quark, c) for c in codigos)
    if isinstance(erro, (TimeoutError, BlockingIOError, ConnectionError)):
        return True
    return False


def _capturar_snapshot_criado(
    gfile: Gio.File,
    pasta: bool = False,
    filhos: list[dict] | None = None,
) -> dict:
    """Registra metadados do item recém-criado para desfazer com segurança."""
    if pasta:
        return {
            "gfile": gfile,
            "pasta": True,
            "symlink": False,
            "filhos": list(filhos) if filhos else [],
        }
    info = _query_info_safe(
        gfile,
        "standard::type,standard::size,standard::is-symlink,standard::symlink-target,time::modified,time::modified-usec",
        None,
    )
    if info is not None and info.get_is_symlink():
        return {
            "gfile": gfile,
            "pasta": False,
            "symlink": True,
            "target": info.get_symlink_target(),
        }
    tamanho = int(info.get_size() or 0) if info is not None else -1
    try:
        mtime = int(info.get_attribute_uint64("time::modified") or 0) if info is not None else -1
    except (AttributeError, TypeError, ValueError):
        mtime = -1
    try:
        mtime_usec = int(info.get_attribute_uint32("time::modified-usec") or 0) if info is not None else -1
    except (AttributeError, TypeError, ValueError):
        mtime_usec = -1
    return {
        "gfile": gfile,
        "pasta": False,
        "symlink": False,
        "tamanho": tamanho,
        "mtime": mtime,
        "mtime_usec": mtime_usec,
    }


def _item_criado_inalterado(entry: dict) -> tuple[bool, str]:
    """Confere se um item criado por copiar/criar continua idêntico ao registrado."""
    gfile: Gio.File = entry["gfile"]
    info = gfile.query_info(
        "standard::type,standard::size,standard::is-symlink,standard::symlink-target,time::modified,time::modified-usec",
        Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,
        None,
    )
    if entry.get("pasta"):
        if info.get_is_symlink() or info.get_file_type() != Gio.FileType.DIRECTORY:
            return False, f"{_nome_display(gfile)}: não é mais uma pasta."
        filhos_esperados = entry.get("filhos", [])
        mapa_filhos = {f["gfile"].get_basename(): f for f in filhos_esperados}
        enumerator = gfile.enumerate_children(
            "standard::name",
            Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,
            None,
        )
        nomes_atuais: set[str] = set()
        try:
            while True:
                cinfo = enumerator.next_file(None)
                if cinfo is None:
                    break
                cname = cinfo.get_name() or ""
                nomes_atuais.add(cname)
        finally:
            try:
                enumerator.close(None)
            except GLib.Error:
                pass
        if nomes_atuais != set(mapa_filhos.keys()):
            return False, f"{_nome_display(gfile)}: o conteúdo da pasta foi alterado."
        for fentry in filhos_esperados:
            ok, motivo = _item_criado_inalterado(fentry)
            if not ok:
                return False, motivo
        return True, ""

    if entry.get("symlink"):
        if not info.get_is_symlink():
            return False, f"{_nome_display(gfile)}: não é mais um atalho."
        if entry.get("target") is not None and info.get_symlink_target() != entry.get("target"):
            return False, f"{_nome_display(gfile)}: o destino do atalho foi alterado."
        return True, ""

    if info.get_is_symlink() or info.get_file_type() == Gio.FileType.DIRECTORY:
        return False, f"{_nome_display(gfile)}: o tipo do item foi alterado."
    if entry.get("tamanho", -1) < 0 or entry.get("mtime", -1) < 0:
        return False, f"{_nome_display(gfile)}: não foi possível confirmar que o arquivo continua igual."
    if entry.get("tamanho", -1) >= 0 and int(info.get_size() or 0) != entry["tamanho"]:
        return False, f"{_nome_display(gfile)}: o tamanho do arquivo foi alterado."
    if entry.get("mtime", -1) >= 0:
        try:
            mtime_atual = int(info.get_attribute_uint64("time::modified") or 0)
        except (AttributeError, TypeError, ValueError):
            mtime_atual = -1
        if mtime_atual != entry["mtime"]:
            return False, f"{_nome_display(gfile)}: o arquivo foi modificado."
    if entry.get("mtime_usec", -1) >= 0:
        try:
            usec_atual = int(info.get_attribute_uint32("time::modified-usec") or 0)
        except (AttributeError, TypeError, ValueError):
            usec_atual = -1
        if usec_atual != entry["mtime_usec"]:
            return False, f"{_nome_display(gfile)}: o arquivo foi modificado."
    return True, ""


def _query_info_safe(
    gfile: Gio.File,
    atributos: str = ATRIBUTOS_MIN,
    cancel: Gio.Cancellable | None = None,
) -> Gio.FileInfo | None:
    try:
        return gfile.query_info(atributos, Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS, cancel)
    except GLib.Error:
        return None


def _nome_display(gfile: Gio.File) -> str:
    return gfile.get_basename() or gfile.get_uri()


def _caminho_real_local(gfile: Gio.File) -> str | None:
    path = gfile.get_path()
    if path is None:
        return None
    try:
        return os.path.realpath(path)
    except OSError:
        return os.path.abspath(path)


def _eh_mesma_pasta_ou_filho(origem: Gio.File, destino: Gio.File) -> bool:
    """Retorna True se 'destino' for a própria 'origem' ou estiver dentro dela."""
    if origem.equal(destino) or destino.has_prefix(origem):
        return True
    orig_real = _caminho_real_local(origem)
    dest_real = _caminho_real_local(destino)
    if orig_real and dest_real:
        try:
            if os.path.commonpath([orig_real, dest_real]) == orig_real:
                return True
        except ValueError:
            pass
    return False


def _mesmo_pai(a: Gio.File, b: Gio.File) -> bool:
    pai = a.get_parent()
    if pai is None:
        return False
    if pai.equal(b):
        return True
    pai_real = _caminho_real_local(pai)
    b_real = _caminho_real_local(b)
    if pai_real and b_real:
        return pai_real == b_real
    return False


def _nome_unico(pai: Gio.File, base: str, ext: str = "", cancel: Gio.Cancellable | None = None) -> Gio.File:
    """Gera nome único '<base><ext>', '<base> (2)<ext>', '<base> (3)<ext>'..."""
    candidato = pai.get_child(f"{base}{ext}")
    if not _existe(candidato, cancel):
        return candidato
    n = 2
    while True:
        candidato = pai.get_child(f"{base} ({n}){ext}")
        if not _existe(candidato, cancel):
            return candidato
        n += 1


def _nome_copia(pai: Gio.File, nome: str, pasta: bool = False, cancel: Gio.Cancellable | None = None) -> Gio.File:
    """Gera 'nome - Copia.ext', 'nome - Copia (2).ext'..."""
    radical, ext = _separar_nome_ext(nome, pasta=pasta)
    base = f"{radical} - Copia"
    return _nome_unico(pai, base, ext, cancel=cancel)


def _nome_manter_ambos(pai: Gio.File, nome: str, pasta: bool = False, cancel: Gio.Cancellable | None = None) -> Gio.File:
    """Gera 'nome (2).ext', 'nome (3).ext'..."""
    radical, ext = _separar_nome_ext(nome, pasta=pasta)
    n = 2
    while True:
        candidato = pai.get_child(f"{radical} ({n}){ext}")
        if not _existe(candidato, cancel):
            return candidato
        n += 1


def _gerar_temp(pai: Gio.File, cancel: Gio.Cancellable | None = None) -> Gio.File:
    """Gera caminho temporário exclusivo '.~copiando-XXXX' na pasta de destino."""
    for _ in range(32):
        nome = f"{PREFIXO_TEMP}{secrets.token_hex(4)}"
        candidato = pai.get_child(nome)
        if not _existe(candidato, cancel):
            return candidato
    return pai.get_child(f"{PREFIXO_TEMP}{secrets.token_hex(8)}")


def _mesmo_disco(a: Gio.File, b_pasta: Gio.File, cancel: Gio.Cancellable | None = None) -> bool:
    """Verifica se 'a' e a pasta 'b_pasta' pertencem ao mesmo sistema de arquivos."""
    info_a = _query_info_safe(a, "id::filesystem", cancel)
    info_b = _query_info_safe(b_pasta, "id::filesystem", cancel)
    if info_a and info_b:
        fs_a = info_a.get_attribute_string("id::filesystem")
        fs_b = info_b.get_attribute_string("id::filesystem")
        if fs_a and fs_b:
            return fs_a == fs_b
    path_a = a.get_path()
    path_b = b_pasta.get_path()
    if path_a and path_b:
        try:
            return os.lstat(path_a).st_dev == os.stat(path_b).st_dev
        except OSError:
            pass
    return False


def _apagar_temp_seguro(tmp_file: Gio.File | None) -> None:
    """Remove SOMENTE um arquivo temporário criado por nós."""
    if tmp_file is None:
        return
    nome = tmp_file.get_basename() or ""
    if not nome.startswith(PREFIXO_TEMP):
        return
    try:
        tmp_file.delete(None)
    except GLib.Error:
        pass


def _registrar_desfazer(acao: dict) -> None:
    with _lock_desfazer:
        _pilha_desfazer.append(acao)


def _recolocar_desfazer(acao: dict) -> None:
    with _lock_desfazer:
        _pilha_desfazer.append(acao)


# ---------------------------------------------------------------------------
# Listagem assíncrona
# ---------------------------------------------------------------------------

def listar(
    gfile: Gio.File,
    cancel: Gio.Cancellable | None,
    ao_lote: Callable[[list[Item]], None],
    ao_fim: Callable[[str | None], None],
) -> threading.Thread:
    """Lista o conteúdo de gfile em thread separada, emitindo lotes de 100 itens."""

    def _worker():
        enumerator = None
        lote: list[Item] = []
        try:
            enumerator = gfile.enumerate_children(
                ATRIBUTOS_LISTAR,
                Gio.FileQueryInfoFlags.NONE,
                cancel,
            )
            while True:
                if cancel and cancel.is_cancelled():
                    break
                info = enumerator.next_file(cancel)
                if info is None:
                    break
                child = enumerator.get_child(info)
                lote.append(_item_de_info(child, info))
                if len(lote) >= LOTE_TAMANHO:
                    enviar = lote
                    lote = []
                    _chamar_ui(ao_lote, enviar)
            if lote and not (cancel and cancel.is_cancelled()):
                _chamar_ui(ao_lote, lote)
            _chamar_ui(ao_fim, None)
        except GLib.Error as e:
            if lote and not (cancel and cancel.is_cancelled()):
                _chamar_ui(ao_lote, lote)
            if _eh_cancelado(e):
                _chamar_ui(ao_fim, None)
            else:
                _chamar_ui(ao_fim, _msg_erro(e, contexto_pasta=True))
        except Exception as e:
            _chamar_ui(ao_fim, _msg_erro(e, contexto_pasta=True))
        finally:
            if enumerator is not None:
                try:
                    enumerator.close(None)
                except GLib.Error:
                    pass

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    return t


# ---------------------------------------------------------------------------
# Pesquisa recursiva
# ---------------------------------------------------------------------------

def pesquisar(
    gfile: Gio.File,
    texto: str,
    cancel: Gio.Cancellable | None,
    ao_lote: Callable[[list[Item]], None],
    ao_fim: Callable[[str | None], None],
) -> threading.Thread:
    """Pesquisa recursivamente por nome (sem links simbólicos, sem ocultos, limite 2000)."""
    termo = (texto or "").strip().casefold()

    def _worker():
        encontrados = 0
        lote: list[Item] = []
        fila: deque[Gio.File] = deque([gfile])
        try:
            if not termo:
                _chamar_ui(ao_fim, None)
                return

            while fila and encontrados < LIMITE_PESQUISA:
                if cancel and cancel.is_cancelled():
                    break
                pasta_atual = fila.popleft()
                enumerator = None
                try:
                    enumerator = pasta_atual.enumerate_children(
                        ATRIBUTOS_LISTAR,
                        Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,
                        cancel,
                    )
                    while encontrados < LIMITE_PESQUISA:
                        if cancel and cancel.is_cancelled():
                            break
                        info = enumerator.next_file(cancel)
                        if info is None:
                            break
                        nome = info.get_display_name() or info.get_name() or ""
                        nome_raw = info.get_name() or nome
                        if info.get_is_hidden() or info.get_is_backup() or nome_raw.startswith("."):
                            continue
                        is_symlink = bool(info.get_is_symlink())
                        child = enumerator.get_child(info)
                        ftype = info.get_file_type()
                        if ftype == Gio.FileType.DIRECTORY and not is_symlink:
                            fila.append(child)
                        if termo in nome.casefold():
                            lote.append(_item_de_info(child, info))
                            encontrados += 1
                            if len(lote) >= LOTE_TAMANHO:
                                enviar = lote
                                lote = []
                                _chamar_ui(ao_lote, enviar)
                except GLib.Error as e:
                    if _eh_cancelado(e):
                        break
                    # Subpasta sem permissão ou inacessível: ignora e continua pesquisa
                    continue
                finally:
                    if enumerator is not None:
                        try:
                            enumerator.close(None)
                        except GLib.Error:
                            pass

            if lote and not (cancel and cancel.is_cancelled()):
                _chamar_ui(ao_lote, lote)
            _chamar_ui(ao_fim, None)
        except GLib.Error as e:
            if _eh_cancelado(e):
                _chamar_ui(ao_fim, None)
            else:
                _chamar_ui(ao_fim, _msg_erro(e, contexto_pasta=True))
        except Exception as e:
            _chamar_ui(ao_fim, _msg_erro(e, contexto_pasta=True))

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    return t


# ---------------------------------------------------------------------------
# Propriedades (soma recursiva de pasta)
# ---------------------------------------------------------------------------

def propriedades_pasta(
    gfile: Gio.File,
    cancel: Gio.Cancellable | None,
    ao_parcial: Callable[[int, int, int, bool], None],
) -> threading.Thread:
    """Soma tamanho total, quantidade de arquivos e subpastas em thread separada.

    Chama ao_parcial(bytes_total, qtd_arquivos, qtd_pastas, concluido) via GLib.idle_add.
    """

    def _worker():
        total_bytes = 0
        arquivos = 0
        pastas = 0
        ultimo_aviso = 0.0
        fila: deque[Gio.File] = deque([gfile])

        while fila:
            if cancel and cancel.is_cancelled():
                break
            atual = fila.popleft()
            enumerator = None
            try:
                enumerator = atual.enumerate_children(
                    "standard::name,standard::type,standard::size,standard::is-symlink",
                    Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,
                    cancel,
                )
                while True:
                    if cancel and cancel.is_cancelled():
                        break
                    info = enumerator.next_file(cancel)
                    if info is None:
                        break
                    is_symlink = bool(info.get_is_symlink())
                    ftype = info.get_file_type()
                    if ftype == Gio.FileType.DIRECTORY and not is_symlink:
                        pastas += 1
                        fila.append(enumerator.get_child(info))
                    else:
                        arquivos += 1
                        if not is_symlink:
                            total_bytes += int(info.get_size() or 0)
                    agora = time.monotonic()
                    if agora - ultimo_aviso >= INTERVALO_PROGRESSO:
                        ultimo_aviso = agora
                        _chamar_ui(ao_parcial, total_bytes, arquivos, pastas, False)
            except GLib.Error as e:
                if _eh_cancelado(e):
                    break
                continue
            finally:
                if enumerator is not None:
                    try:
                        enumerator.close(None)
                    except GLib.Error:
                        pass

        _chamar_ui(ao_parcial, total_bytes, arquivos, pastas, True)

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    return t


# ---------------------------------------------------------------------------
# Tarefa (copiar, mover, lixeira, excluir, restaurar)
# ---------------------------------------------------------------------------

class Tarefa:
    """Executa operações de arquivo seguras em thread separada."""

    def __init__(
        self,
        tipo: str,
        origens: list[Gio.File] | tuple[Gio.File, ...],
        destino: Gio.File | None = None,
    ) -> None:
        if tipo not in ("copiar", "mover", "lixeira", "excluir", "restaurar"):
            raise ValueError(f"Tipo de tarefa inválido: {tipo}")
        self.tipo = tipo
        self.origens = list(origens)
        self.destino = destino
        self.sem_lixeira: list[Gio.File] = []  # itens cujo disco nao tem Lixeira
        self._cancel = Gio.Cancellable()
        self._thread: threading.Thread | None = None
        self._feitos_bytes = 0
        self._total_bytes = 0
        self._ultimo_progresso = 0.0
        self._decisao_todos: str | None = None
        self._evento_conflito_atual: threading.Event | None = None
        self._ao_progresso: Callable | None = None
        self._ao_conflito: Callable | None = None
        self._ao_fim: Callable | None = None

    def cancelar(self) -> None:
        """Solicita cancelamento imediato da tarefa."""
        self._cancel.cancel()
        ev = self._evento_conflito_atual
        if ev is not None:
            ev.set()

    def iniciar(
        self,
        ao_progresso: Callable[[int, int, str], None] | None,
        ao_conflito: Callable[[Gio.File, Gio.File, Callable], None] | None,
        ao_fim: Callable[[list[Gio.File], list[str], bool], None] | None,
    ) -> threading.Thread:
        """Inicia a operação em background."""
        self._ao_progresso = ao_progresso
        self._ao_conflito = ao_conflito
        self._ao_fim = ao_fim
        self._thread = threading.Thread(target=self._executar, daemon=True)
        self._thread.start()
        return self._thread

    # --- progresso e conflito ---

    def _notificar_progresso(self, item_atual: str, forcar: bool = False) -> None:
        if self._ao_progresso is None:
            return
        agora = time.monotonic()
        if not forcar and agora - self._ultimo_progresso < INTERVALO_PROGRESSO:
            return
        self._ultimo_progresso = agora
        _chamar_ui(self._ao_progresso, self._feitos_bytes, self._total_bytes, item_atual)

    def _perguntar_conflito(self, origem: Gio.File, destino: Gio.File) -> str:
        """Consulta conflito na thread do GTK; retorna substituir|ignorar|manter_ambos|cancelar."""
        if self._cancel.is_cancelled():
            return "cancelar"
        if self._decisao_todos in ("substituir", "ignorar", "manter_ambos"):
            return self._decisao_todos
        if self._ao_conflito is None:
            return "ignorar"

        evento = threading.Event()
        resposta = ["cancelar", False]
        self._evento_conflito_atual = evento

        def responder(acao: str, para_todos: bool = False) -> None:
            if acao not in ("substituir", "ignorar", "manter_ambos", "cancelar"):
                acao = "cancelar"
            resposta[0] = acao
            resposta[1] = bool(para_todos)
            evento.set()

        def _chamar_conflito():
            try:
                self._ao_conflito(origem, destino, responder)
            except Exception:
                responder("cancelar")
            return False

        GLib.idle_add(_chamar_conflito)

        while not evento.wait(0.1):
            if self._cancel.is_cancelled():
                self._evento_conflito_atual = None
                return "cancelar"

        self._evento_conflito_atual = None
        if self._cancel.is_cancelled():
            return "cancelar"

        acao, para_todos = resposta
        if acao == "cancelar":
            self._cancel.cancel()
            return "cancelar"
        if para_todos and acao in ("substituir", "ignorar", "manter_ambos"):
            self._decisao_todos = acao
        return acao

    # --- cálculo de tamanho total ---

    def _calcular_total(self) -> int:
        if self.tipo not in ("copiar", "mover"):
            return 0
        total = 0
        for origem in self.origens:
            if self._cancel.is_cancelled():
                break
            total += self._somar_item(origem)
        return total

    def _somar_item(self, gfile: Gio.File) -> int:
        info = _query_info_safe(gfile, "standard::type,standard::size,standard::is-symlink", self._cancel)
        if info is None:
            return 0
        if info.get_is_symlink():
            return 0
        if info.get_file_type() != Gio.FileType.DIRECTORY:
            return int(info.get_size() or 0)
        total = 0
        fila: deque[Gio.File] = deque([gfile])
        while fila:
            if self._cancel.is_cancelled():
                break
            pasta = fila.popleft()
            enumerator = None
            try:
                enumerator = pasta.enumerate_children(
                    "standard::name,standard::type,standard::size,standard::is-symlink",
                    Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,
                    self._cancel,
                )
                while True:
                    if self._cancel.is_cancelled():
                        break
                    child_info = enumerator.next_file(self._cancel)
                    if child_info is None:
                        break
                    if child_info.get_is_symlink():
                        continue
                    if child_info.get_file_type() == Gio.FileType.DIRECTORY:
                        fila.append(enumerator.get_child(child_info))
                    else:
                        total += int(child_info.get_size() or 0)
            except GLib.Error:
                continue
            finally:
                if enumerator is not None:
                    try:
                        enumerator.close(None)
                    except GLib.Error:
                        pass
        return total

    # --- execução principal ---

    def _executar(self) -> None:
        feitos: list[Gio.File] = []
        erros: list[str] = []
        try:
            self._total_bytes = self._calcular_total()
            if self.tipo == "copiar":
                self._exec_copiar(feitos, erros)
            elif self.tipo == "mover":
                self._exec_mover(feitos, erros)
            elif self.tipo == "lixeira":
                self._exec_lixeira(feitos, erros)
            elif self.tipo == "excluir":
                self._exec_excluir(feitos, erros)
            elif self.tipo == "restaurar":
                self._exec_restaurar(feitos, erros)
        except GLib.Error as e:
            if not _eh_cancelado(e):
                erros.append(_msg_erro(e))
        except Exception as e:
            erros.append(_msg_erro(e))
        finally:
            self._notificar_progresso("", forcar=True)
            _chamar_ui(self._ao_fim, feitos, erros, self._cancel.is_cancelled())

    # --- operações seguras de arquivo / link / pasta ---

    def _copiar_symlink(self, origem: Gio.File, dest: Gio.File, info: Gio.FileInfo, sobrescrever: bool) -> Gio.File:
        alvo = info.get_symlink_target()
        if alvo is None:
            raise OSError("Não foi possível ler o destino do link simbólico.")
        pai = dest.get_parent()
        if pai is None:
            raise OSError("Pasta de destino inválida.")
        tmp = _gerar_temp(pai, self._cancel)
        try:
            tmp.make_symbolic_link(alvo, self._cancel)
            flags = Gio.FileCopyFlags.NO_FALLBACK_FOR_MOVE | Gio.FileCopyFlags.NOFOLLOW_SYMLINKS
            if sobrescrever:
                flags |= Gio.FileCopyFlags.OVERWRITE
            tmp.move(dest, flags, self._cancel, None, None)
            tmp = None
            return dest
        finally:
            _apagar_temp_seguro(tmp)

    def _copiar_arquivo_seguro(
        self,
        origem: Gio.File,
        dest: Gio.File,
        info: Gio.FileInfo,
        sobrescrever: bool,
        fazer_fsync: bool = False,
    ) -> int:
        """Copia arquivo para '.~copiando-XXXX' na pasta destino e só então renomeia.

        Retorna a quantidade de bytes efetivamente gravados.
        """
        pai = dest.get_parent()
        if pai is None:
            raise OSError("Pasta de destino inválida.")
        tmp = _gerar_temp(pai, self._cancel)
        nome_exib = info.get_display_name() or _nome_display(origem)
        in_stream = None
        out_stream = None
        bytes_gravados = 0
        try:
            in_stream = origem.read(self._cancel)
            out_stream = tmp.create(Gio.FileCreateFlags.PRIVATE | Gio.FileCreateFlags.REPLACE_DESTINATION, self._cancel)
            while True:
                if self._cancel.is_cancelled():
                    raise GLib.Error.new_literal(
                        Gio.io_error_quark(),
                        "Operação cancelada.",
                        Gio.IOErrorEnum.CANCELLED,
                    )
                chunk = in_stream.read_bytes(BUFFER_COPIA, self._cancel)
                n = chunk.get_size()
                if n == 0:
                    break
                out_stream.write_all(chunk.get_data(), self._cancel)
                bytes_gravados += n
                self._feitos_bytes += n
                self._notificar_progresso(nome_exib)

            out_stream.close(self._cancel)
            out_stream = None
            in_stream.close(self._cancel)
            in_stream = None

            # Confere se o tamanho gravado bate com o esperado
            tamanho_origem = int(info.get_size() or 0)
            if bytes_gravados != tamanho_origem:
                raise OSError(
                    f"Tamanho divergente ao copiar '{nome_exib}' "
                    f"({bytes_gravados} de {tamanho_origem} bytes)."
                )

            # Preserva data de modificação e permissões (melhor esforço)
            self._preservar_atributos(tmp, info)

            # Força escrita física antes de renomear quando apagar origem ou outro disco
            if fazer_fsync:
                _fsync_local(tmp)

            # Garante que nunca sobrescreve sem permissão
            if not sobrescrever and _existe(dest, self._cancel):
                raise FileExistsError("Já existe um item com este nome no destino.")

            flags = Gio.FileCopyFlags.NO_FALLBACK_FOR_MOVE | Gio.FileCopyFlags.NOFOLLOW_SYMLINKS
            if sobrescrever:
                flags |= Gio.FileCopyFlags.OVERWRITE
            try:
                tmp.move(dest, flags, self._cancel, None, None)
                tmp = None
                return bytes_gravados
            except GLib.Error as e_move:
                if (
                    not e_move.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_SUPPORTED)
                    or sobrescrever
                    or _existe(dest, self._cancel)
                ):
                    raise
                # MTP/rede sem rename: copia direto para o nome final SOMENTE se não existir
                _apagar_temp_seguro(tmp)
                tmp = None
                bytes_direto = 0
                criou_dest = False
                in_stream = origem.read(self._cancel)
                out_stream = dest.create(Gio.FileCreateFlags.PRIVATE, self._cancel)
                criou_dest = True
                try:
                    while True:
                        if self._cancel.is_cancelled():
                            raise GLib.Error.new_literal(
                                Gio.io_error_quark(),
                                "Operação cancelada.",
                                Gio.IOErrorEnum.CANCELLED,
                            )
                        chunk = in_stream.read_bytes(BUFFER_COPIA, self._cancel)
                        n = chunk.get_size()
                        if n == 0:
                            break
                        out_stream.write_all(chunk.get_data(), self._cancel)
                        bytes_direto += n
                    out_stream.close(self._cancel)
                    out_stream = None
                    in_stream.close(self._cancel)
                    in_stream = None
                    if bytes_direto != tamanho_origem:
                        raise OSError(
                            f"Tamanho divergente ao copiar '{nome_exib}' "
                            f"({bytes_direto} de {tamanho_origem} bytes)."
                        )
                    self._preservar_atributos(dest, info)
                    if fazer_fsync:
                        _fsync_local(dest)
                    return bytes_direto
                except Exception:
                    if out_stream is not None:
                        try:
                            out_stream.close(None)
                        except GLib.Error:
                            pass
                        out_stream = None
                    if criou_dest:
                        try:
                            dest.delete(None)
                        except GLib.Error:
                            pass
                    raise
        finally:
            if out_stream is not None:
                try:
                    out_stream.close(None)
                except GLib.Error:
                    pass
            if in_stream is not None:
                try:
                    in_stream.close(None)
                except GLib.Error:
                    pass
            _apagar_temp_seguro(tmp)

    def _preservar_atributos(self, dest: Gio.File, info: Gio.FileInfo) -> None:
        try:
            ts = info.get_attribute_uint64("time::modified")
            if ts:
                dest.set_attribute_uint64("time::modified", ts, Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS, None)
        except (GLib.Error, AttributeError, TypeError):
            pass
        try:
            if info.has_attribute("unix::mode"):
                mode = info.get_attribute_uint32("unix::mode")
                dest.set_attribute_uint32("unix::mode", mode, Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS, None)
        except (GLib.Error, AttributeError, TypeError):
            pass

    def _verificar_tamanho_igual(self, origem: Gio.File, dest: Gio.File, info_orig: Gio.FileInfo) -> bool:
        info_dest = _query_info_safe(dest, "standard::type,standard::size,standard::is-symlink,standard::symlink-target", self._cancel)
        if info_dest is None:
            return False
        if info_orig.get_is_symlink():
            return info_dest.get_is_symlink() and info_orig.get_symlink_target() == info_dest.get_symlink_target()
        return int(info_orig.get_size() or 0) == int(info_dest.get_size() or 0)

    def _copiar_recursivo(
        self,
        origem: Gio.File,
        dest: Gio.File,
        erros: list[str],
        apagar_origem: bool = False,
    ) -> tuple[bool, list[dict]]:
        """Copia item (arquivo, link ou pasta) de forma segura.

        Se apagar_origem=True (mover entre discos), só apaga a origem se tudo
        foi copiado e conferido sem erros.
        Retorna (sucesso_total, lista_snapshots_criados_novos).
        """
        if self._cancel.is_cancelled():
            return False, []

        info = _query_info_safe(origem, ATRIBUTOS_MIN, self._cancel)
        if info is None:
            erros.append(f"{_nome_display(origem)}: Não foi possível ler o item.")
            return False, []

        nome = info.get_display_name() or _nome_display(origem)
        is_symlink = bool(info.get_is_symlink())
        is_dir = info.get_file_type() == Gio.FileType.DIRECTORY and not is_symlink

        self._notificar_progresso(nome)

        # Canal/soquete/dispositivo: abrir para leitura travaria a cópia para sempre
        if info.get_file_type() == Gio.FileType.SPECIAL and not is_symlink:
            erros.append(f"{nome}: arquivo especial do sistema, não pode ser copiado.")
            return False, []

        if is_symlink:
            sobrescrever = False
            try:
                existe_dest = _existe(dest, self._cancel)
            except GLib.Error as e:
                if _eh_cancelado(e):
                    return False, []
                erros.append(f"{nome}: {_msg_erro(e)}")
                return False, []
            if existe_dest:
                decisao = self._perguntar_conflito(origem, dest)
                if decisao == "cancelar":
                    return False, []
                if decisao == "ignorar":
                    return False if apagar_origem else True, []
                if decisao == "manter_ambos":
                    pai = dest.get_parent()
                    if pai is None:
                        erros.append(f"{nome}: Pasta de destino inválida.")
                        return False, []
                    try:
                        dest = _nome_manter_ambos(pai, dest.get_basename() or nome, pasta=False, cancel=self._cancel)
                    except GLib.Error as e:
                        if _eh_cancelado(e):
                            return False, []
                        erros.append(f"{nome}: {_msg_erro(e)}")
                        return False, []
                elif decisao == "substituir":
                    sobrescrever = True
            try:
                self._copiar_symlink(origem, dest, info, sobrescrever)
                criados = [] if sobrescrever else [_capturar_snapshot_criado(dest)]
                if apagar_origem:
                    if not self._verificar_tamanho_igual(origem, dest, info):
                        erros.append(f"{nome}: Verificação falhou; origem mantida.")
                        return False, criados
                    origem.delete(self._cancel)
                return True, criados
            except GLib.Error as e:
                if _eh_cancelado(e):
                    return False, []
                erros.append(f"{nome}: {_msg_erro(e)}")
                return False, []
            except Exception as e:
                erros.append(f"{nome}: {_msg_erro(e)}")
                return False, []

        if not is_dir:
            sobrescrever = False
            try:
                existe_dest = _existe(dest, self._cancel)
            except GLib.Error as e:
                if _eh_cancelado(e):
                    return False, []
                erros.append(f"{nome}: {_msg_erro(e)}")
                return False, []
            if existe_dest:
                decisao = self._perguntar_conflito(origem, dest)
                if decisao == "cancelar":
                    return False, []
                if decisao == "ignorar":
                    return False if apagar_origem else True, []
                if decisao == "manter_ambos":
                    pai = dest.get_parent()
                    if pai is None:
                        erros.append(f"{nome}: Pasta de destino inválida.")
                        return False, []
                    try:
                        dest = _nome_manter_ambos(pai, dest.get_basename() or nome, pasta=False, cancel=self._cancel)
                    except GLib.Error as e:
                        if _eh_cancelado(e):
                            return False, []
                        erros.append(f"{nome}: {_msg_erro(e)}")
                        return False, []
                elif decisao == "substituir":
                    sobrescrever = True
            pai_dest = dest.get_parent()
            fazer_fsync = apagar_origem or (
                pai_dest is not None and not _mesmo_disco(origem, pai_dest, self._cancel)
            )
            try:
                self._copiar_arquivo_seguro(origem, dest, info, sobrescrever, fazer_fsync=fazer_fsync)
                criados = [] if sobrescrever else [_capturar_snapshot_criado(dest)]
                if apagar_origem:
                    if not self._verificar_tamanho_igual(origem, dest, info):
                        erros.append(f"{nome}: Conferência de tamanho falhou; origem mantida.")
                        return False, criados
                    origem.delete(self._cancel)
                return True, criados
            except GLib.Error as e:
                if _eh_cancelado(e):
                    return False, []
                erros.append(f"{nome}: {_msg_erro(e)}")
                return False, []
            except Exception as e:
                erros.append(f"{nome}: {_msg_erro(e)}")
                return False, []

        # Pasta: cria ou mescla com a existente
        try:
            dest_info = dest.query_info(
                "standard::type,standard::is-symlink",
                Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,
                self._cancel,
            )
        except GLib.Error as e:
            if e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_FOUND):
                dest_info = None
            elif _eh_cancelado(e):
                return False, []
            else:
                erros.append(f"{nome}: {_msg_erro(e)}")
                return False, []

        pasta_criada_nova = False
        if dest_info is not None:
            if dest_info.get_is_symlink() or dest_info.get_file_type() != Gio.FileType.DIRECTORY:
                decisao = self._perguntar_conflito(origem, dest)
                if decisao == "cancelar":
                    return False, []
                if decisao == "ignorar":
                    return False if apagar_origem else True, []
                if decisao == "manter_ambos":
                    pai = dest.get_parent()
                    if pai is None:
                        erros.append(f"{nome}: Pasta de destino inválida.")
                        return False, []
                    try:
                        dest = _nome_manter_ambos(pai, dest.get_basename() or nome, pasta=True, cancel=self._cancel)
                        dest.make_directory(self._cancel)
                        pasta_criada_nova = True
                    except GLib.Error as e:
                        if _eh_cancelado(e):
                            return False, []
                        erros.append(f"{nome}: {_msg_erro(e)}")
                        return False, []
                elif decisao == "substituir":
                    pai = dest.get_parent()
                    if pai is None:
                        erros.append(f"{nome}: Pasta de destino inválida.")
                        return False, []
                    backup_tmp = None
                    try:
                        cand = _gerar_temp(pai, self._cancel)
                        dest.move(
                            cand,
                            Gio.FileCopyFlags.NO_FALLBACK_FOR_MOVE | Gio.FileCopyFlags.NOFOLLOW_SYMLINKS,
                            self._cancel,
                            None,
                            None,
                        )
                        backup_tmp = cand
                        dest.make_directory(self._cancel)
                    except GLib.Error as e:
                        if backup_tmp is not None:
                            try:
                                backup_tmp.move(
                                    dest,
                                    Gio.FileCopyFlags.NO_FALLBACK_FOR_MOVE | Gio.FileCopyFlags.NOFOLLOW_SYMLINKS,
                                    None,
                                    None,
                                    None,
                                )
                            except GLib.Error:
                                pass
                        if _eh_cancelado(e):
                            return False, []
                        erros.append(f"{nome}: {_msg_erro(e)}")
                        return False, []
                    except Exception as e:
                        if backup_tmp is not None:
                            try:
                                backup_tmp.move(
                                    dest,
                                    Gio.FileCopyFlags.NO_FALLBACK_FOR_MOVE | Gio.FileCopyFlags.NOFOLLOW_SYMLINKS,
                                    None,
                                    None,
                                    None,
                                )
                            except GLib.Error:
                                pass
                        erros.append(f"{nome}: {_msg_erro(e)}")
                        return False, []
                    if backup_tmp is not None:
                        _apagar_temp_seguro(backup_tmp)
        else:
            try:
                dest.make_directory_with_parents(self._cancel)
                pasta_criada_nova = True
            except GLib.Error as e:
                if _eh_cancelado(e):
                    return False, []
                erros.append(f"{nome}: {_msg_erro(e)}")
                return False, []

        tudo_ok = True
        criados_filhos: list[dict] = []
        enumerator = None
        try:
            enumerator = origem.enumerate_children(
                ATRIBUTOS_MIN,
                Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,
                self._cancel,
            )
            while True:
                if self._cancel.is_cancelled():
                    tudo_ok = False
                    break
                child_info = enumerator.next_file(self._cancel)
                if child_info is None:
                    break
                child_orig = enumerator.get_child(child_info)
                child_name = child_info.get_name() or child_orig.get_basename() or ""
                if not child_name:
                    continue
                child_dest = dest.get_child(child_name)
                ok_filho, snaps_filho = self._copiar_recursivo(
                    child_orig, child_dest, erros, apagar_origem=apagar_origem
                )
                criados_filhos.extend(snaps_filho)
                if not ok_filho:
                    tudo_ok = False
        except GLib.Error as e:
            if not _eh_cancelado(e):
                erros.append(f"{nome}: {_msg_erro(e)}")
            tudo_ok = False
        finally:
            if enumerator is not None:
                try:
                    enumerator.close(None)
                except GLib.Error:
                    pass

        if apagar_origem and tudo_ok and not self._cancel.is_cancelled():
            try:
                origem.delete(self._cancel)
            except GLib.Error as e:
                if not _eh_cancelado(e):
                    erros.append(f"{nome}: Não foi possível remover a pasta de origem ({_msg_erro(e)}).")
                tudo_ok = False

        if pasta_criada_nova:
            return tudo_ok, [_capturar_snapshot_criado(dest, pasta=True, filhos=criados_filhos)]
        return tudo_ok, criados_filhos

    # --- copiar ---

    def _exec_copiar(self, feitos: list[Gio.File], erros: list[str]) -> None:
        if self.destino is None:
            erros.append("Pasta de destino não informada.")
            return
        criados_desfazer: list[dict] = []

        for origem in self.origens:
            if self._cancel.is_cancelled():
                break
            info = _query_info_safe(origem, ATRIBUTOS_MIN, self._cancel)
            if info is None:
                erros.append(f"{_nome_display(origem)}: O item não foi encontrado.")
                continue
            nome = info.get_name() or origem.get_basename() or ""
            is_symlink = bool(info.get_is_symlink())
            is_dir = info.get_file_type() == Gio.FileType.DIRECTORY and not is_symlink

            if is_dir and _eh_mesma_pasta_ou_filho(origem, self.destino):
                erros.append(f"{nome}: Não é possível copiar uma pasta para dentro dela mesma.")
                continue

            try:
                if _mesmo_pai(origem, self.destino):
                    dest = _nome_copia(self.destino, nome, pasta=is_dir, cancel=self._cancel)
                else:
                    dest = self.destino.get_child(nome)
            except GLib.Error as e:
                if _eh_cancelado(e):
                    break
                erros.append(f"{nome}: {_msg_erro(e)}")
                continue

            ok, criados = self._copiar_recursivo(origem, dest, erros, apagar_origem=False)
            if ok:
                feitos.append(origem)
            criados_desfazer.extend(criados)

        if criados_desfazer:
            _registrar_desfazer({
                "tipo": "copiar",
                "descricao": "Desfazer cópia",
                "criados": criados_desfazer,
            })

    # --- mover ---

    def _exec_mover(self, feitos: list[Gio.File], erros: list[str]) -> None:
        if self.destino is None:
            erros.append("Pasta de destino não informada.")
            return
        movidos_desfazer: list[tuple[Gio.File, Gio.File]] = []

        for origem in self.origens:
            if self._cancel.is_cancelled():
                break
            info = _query_info_safe(origem, ATRIBUTOS_MIN, self._cancel)
            if info is None:
                erros.append(f"{_nome_display(origem)}: O item não foi encontrado.")
                continue
            nome = info.get_name() or origem.get_basename() or ""
            is_symlink = bool(info.get_is_symlink())
            is_dir = info.get_file_type() == Gio.FileType.DIRECTORY and not is_symlink

            # Mover para a mesma pasta = nada
            if _mesmo_pai(origem, self.destino):
                feitos.append(origem)
                continue

            if is_dir and _eh_mesma_pasta_ou_filho(origem, self.destino):
                erros.append(f"{nome}: Não é possível mover uma pasta para dentro dela mesma.")
                continue

            dest = self.destino.get_child(nome)
            self._notificar_progresso(nome)

            try:
                dest_existe = _existe(dest, self._cancel)
            except GLib.Error as e:
                if _eh_cancelado(e):
                    break
                erros.append(f"{nome}: {_msg_erro(e)}")
                continue

            if _mesmo_disco(origem, self.destino, self._cancel):
                sobrescrever = False
                if dest_existe:
                    dest_info = _query_info_safe(dest, "standard::type,standard::is-symlink", self._cancel)
                    dest_eh_dir = (
                        dest_info is not None
                        and not dest_info.get_is_symlink()
                        and dest_info.get_file_type() == Gio.FileType.DIRECTORY
                    )
                    if is_dir and dest_eh_dir:
                        # Mesclar pastas existentes perguntando por arquivo em conflito
                        ok, _ = self._copiar_recursivo(origem, dest, erros, apagar_origem=True)
                        if ok:
                            feitos.append(origem)
                        continue
                    decisao = self._perguntar_conflito(origem, dest)
                    if decisao == "cancelar":
                        break
                    if decisao == "ignorar":
                        continue
                    if decisao == "manter_ambos":
                        try:
                            dest = _nome_manter_ambos(self.destino, nome, pasta=is_dir, cancel=self._cancel)
                        except GLib.Error as e:
                            if _eh_cancelado(e):
                                break
                            erros.append(f"{nome}: {_msg_erro(e)}")
                            continue
                    elif decisao == "substituir":
                        sobrescrever = True

                flags = Gio.FileCopyFlags.NO_FALLBACK_FOR_MOVE | Gio.FileCopyFlags.NOFOLLOW_SYMLINKS
                if sobrescrever:
                    flags |= Gio.FileCopyFlags.OVERWRITE
                try:
                    origem.move(dest, flags, self._cancel, None, None)
                    feitos.append(origem)
                    if not sobrescrever:
                        movidos_desfazer.append((origem, dest))
                    continue
                except GLib.Error as e:
                    if _eh_cancelado(e):
                        break
                    if not e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_SUPPORTED):
                        erros.append(f"{nome}: {_msg_erro(e)}")
                        continue
                    # Se o sistema devolveu NOT_SUPPORTED, cai para cópia segura + apagar origem

            # Entre discos: copiar, conferir tamanho, só então apagar origem
            ok, criados = self._copiar_recursivo(origem, dest, erros, apagar_origem=True)
            if ok:
                feitos.append(origem)
                if not dest_existe and len(criados) == 1:
                    g_criado = criados[0]["gfile"]
                    pai_criado = g_criado.get_parent()
                    if pai_criado is not None and pai_criado.equal(self.destino):
                        movidos_desfazer.append((origem, g_criado))

        if movidos_desfazer:
            _registrar_desfazer({
                "tipo": "mover",
                "descricao": "Desfazer mover",
                "pares": movidos_desfazer,
            })

    # --- lixeira ---

    def _exec_lixeira(self, feitos: list[Gio.File], erros: list[str]) -> None:
        itens_lixeira: list[str] = []
        for origem in self.origens:
            if self._cancel.is_cancelled():
                break
            nome = _nome_display(origem)
            self._notificar_progresso(nome)
            path_orig = origem.get_path()
            try:
                origem.trash(self._cancel)
                feitos.append(origem)
                if path_orig:
                    itens_lixeira.append(path_orig)
            except GLib.Error as e:
                if _eh_cancelado(e):
                    break
                if e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_SUPPORTED):
                    # Nunca excluir permanentemente por conta própria
                    self.sem_lixeira.append(origem)
                    erros.append(f"{nome}: {ERRO_LIXEIRA_NAO_SUPORTADA}")
                else:
                    erros.append(f"{nome}: {_msg_erro(e)}")
            except Exception as e:
                erros.append(f"{nome}: {_msg_erro(e)}")

        if itens_lixeira:
            _registrar_desfazer({
                "tipo": "lixeira",
                "descricao": "Desfazer exclusão",
                "orig_paths": itens_lixeira,
            })

    # --- excluir permanentemente ---

    def _excluir_recursivo(self, gfile: Gio.File, erros: list[str]) -> bool:
        if self._cancel.is_cancelled():
            return False
        info = _query_info_safe(gfile, "standard::type,standard::display-name,standard::is-symlink", self._cancel)
        if info is None:
            erros.append(f"{_nome_display(gfile)}: O item não foi encontrado.")
            return False
        nome = info.get_display_name() or _nome_display(gfile)
        self._notificar_progresso(nome)

        # Links simbólicos: apaga somente o link, nunca segue.
        # Na Lixeira o item de primeiro nível é apagado inteiro de uma vez (o gvfs
        # não permite apagar os filhos um a um).
        if (
            gfile.has_uri_scheme("trash")
            or info.get_is_symlink()
            or info.get_file_type() != Gio.FileType.DIRECTORY
        ):
            try:
                gfile.delete(self._cancel)
                return True
            except GLib.Error as e:
                if not _eh_cancelado(e):
                    erros.append(f"{nome}: {_msg_erro(e)}")
                return False

        ok = True
        enumerator = None
        try:
            enumerator = gfile.enumerate_children(
                "standard::name,standard::type,standard::display-name,standard::is-symlink",
                Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,
                self._cancel,
            )
            filhos: list[Gio.File] = []
            while True:
                if self._cancel.is_cancelled():
                    ok = False
                    break
                child_info = enumerator.next_file(self._cancel)
                if child_info is None:
                    break
                filhos.append(enumerator.get_child(child_info))
        except GLib.Error as e:
            if not _eh_cancelado(e):
                erros.append(f"{nome}: {_msg_erro(e)}")
            return False
        finally:
            if enumerator is not None:
                try:
                    enumerator.close(None)
                except GLib.Error:
                    pass

        for filho in filhos:
            if self._cancel.is_cancelled():
                ok = False
                break
            if not self._excluir_recursivo(filho, erros):
                ok = False

        if ok and not self._cancel.is_cancelled():
            try:
                gfile.delete(self._cancel)
            except GLib.Error as e:
                if not _eh_cancelado(e):
                    erros.append(f"{nome}: {_msg_erro(e)}")
                return False
        return ok

    def _exec_excluir(self, feitos: list[Gio.File], erros: list[str]) -> None:
        for origem in self.origens:
            if self._cancel.is_cancelled():
                break
            if self._excluir_recursivo(origem, erros):
                feitos.append(origem)

    # --- restaurar da lixeira ---

    def _exec_restaurar(self, feitos: list[Gio.File], erros: list[str]) -> None:
        for origem in self.origens:
            if self._cancel.is_cancelled():
                break
            info = _query_info_safe(origem, ATRIBUTOS_MIN, self._cancel)
            if info is None:
                erros.append(f"{_nome_display(origem)}: Item não encontrado na Lixeira.")
                continue
            nome = info.get_display_name() or _nome_display(origem)
            self._notificar_progresso(nome)
            orig_path = info.get_attribute_as_string("trash::orig-path")
            if not orig_path:
                erros.append(f"{nome}: Local original desconhecido.")
                continue
            dest = (
                Gio.File.new_for_uri(orig_path)
                if "://" in orig_path
                else Gio.File.new_for_path(orig_path)
            )
            pai = dest.get_parent()
            try:
                if pai is not None and not _existe(pai, self._cancel):
                    pai.make_directory_with_parents(self._cancel)
                existe_dest = _existe(dest, self._cancel)
            except GLib.Error as e:
                if _eh_cancelado(e):
                    break
                erros.append(f"{nome}: {_msg_erro(e)}")
                continue

            sobrescrever = False
            if existe_dest:
                decisao = self._perguntar_conflito(origem, dest)
                if decisao == "cancelar":
                    break
                if decisao == "ignorar":
                    continue
                if decisao == "manter_ambos":
                    if pai is None:
                        erros.append(f"{nome}: Pasta original inválida.")
                        continue
                    is_dir = info.get_file_type() == Gio.FileType.DIRECTORY and not info.get_is_symlink()
                    try:
                        dest = _nome_manter_ambos(pai, dest.get_basename() or nome, pasta=is_dir, cancel=self._cancel)
                    except GLib.Error as e:
                        if _eh_cancelado(e):
                            break
                        erros.append(f"{nome}: {_msg_erro(e)}")
                        continue
                elif decisao == "substituir":
                    sobrescrever = True

            flags = Gio.FileCopyFlags.NO_FALLBACK_FOR_MOVE | Gio.FileCopyFlags.NOFOLLOW_SYMLINKS
            if sobrescrever:
                flags |= Gio.FileCopyFlags.OVERWRITE
            try:
                origem.move(dest, flags, self._cancel, None, None)
                feitos.append(origem)
            except GLib.Error as e:
                if _eh_cancelado(e):
                    break
                if e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_SUPPORTED):
                    # Copia tudo e só então apaga o item inteiro da Lixeira
                    n_erros = len(erros)
                    ok, _ = self._copiar_recursivo(origem, dest, erros, apagar_origem=False)
                    if ok and len(erros) == n_erros and not self._cancel.is_cancelled():
                        if self._excluir_recursivo(origem, erros):
                            feitos.append(origem)
                else:
                    erros.append(f"{nome}: {_msg_erro(e)}")


# ---------------------------------------------------------------------------
# Criação, renomear e atalho
# ---------------------------------------------------------------------------

def criar_pasta(gfile_pai: Gio.File) -> Gio.File:
    """Cria 'Nova pasta', 'Nova pasta (2)'... na pasta informada."""
    dest = _nome_unico(gfile_pai, "Nova pasta", "")
    dest.make_directory(None)
    _registrar_desfazer({
        "tipo": "criar",
        "descricao": "Desfazer nova pasta",
        "gfile": dest,
        "snapshot": _capturar_snapshot_criado(dest, pasta=True, filhos=[]),
    })
    return dest


def criar_texto(gfile_pai: Gio.File) -> Gio.File:
    """Cria 'Novo Documento de Texto.txt', 'Novo Documento de Texto (2).txt'..."""
    dest = _nome_unico(gfile_pai, "Novo Documento de Texto", ".txt")
    stream = dest.create(Gio.FileCreateFlags.NONE, None)
    stream.close(None)
    _registrar_desfazer({
        "tipo": "criar",
        "descricao": "Desfazer novo documento",
        "gfile": dest,
        "snapshot": _capturar_snapshot_criado(dest, pasta=False),
    })
    return dest


def _so_muda_caixa(atual: Gio.File, destino: Gio.File) -> bool:
    """Pendrive FAT/NTFS: 'foto' -> 'Foto' encontra o próprio arquivo, não um conflito."""
    a, d = atual.get_path(), destino.get_path()
    if not a or not d or os.path.basename(a).lower() != os.path.basename(d).lower():
        return False
    try:
        return os.path.samefile(a, d) and os.path.basename(d) not in os.listdir(os.path.dirname(d))
    except OSError:
        return False


def renomear(gfile: Gio.File, novo: str) -> Gio.File:
    """Renomeia gfile validando contra vazio, '/', '.', '..' e nomes existentes."""
    if not isinstance(novo, str):
        raise ValueError("Nome inválido.")
    limpo = novo.strip()
    if not limpo:
        raise ValueError("O nome não pode ficar vazio.")
    if "/" in limpo or "\x00" in limpo:
        raise ValueError("O nome não pode conter '/'.")
    if limpo in (".", ".."):
        raise ValueError("Nome de arquivo inválido.")

    info = _query_info_safe(gfile, "standard::name,standard::display-name", None)
    nome_atual = (info.get_name() if info else None) or gfile.get_basename() or ""
    if limpo == nome_atual:
        return gfile

    pai = gfile.get_parent()
    if pai is not None:
        destino = pai.get_child(limpo)
        if _existe(destino, None):
            if not _so_muda_caixa(gfile, destino):
                raise FileExistsError(f"Já existe um item chamado '{limpo}'.")

    novo_gfile = gfile.set_display_name(limpo, None)
    _registrar_desfazer({
        "tipo": "renomear",
        "descricao": "Desfazer renomear",
        "gfile_novo": novo_gfile,
        "nome_antigo": nome_atual,
    })
    return novo_gfile


def criar_atalho(gfile: Gio.File) -> Gio.File:
    """Cria um link simbólico 'nome - Atalho' na mesma pasta."""
    pai = gfile.get_parent()
    if pai is None:
        raise ValueError("Não é possível criar atalho para este local.")
    alvo = gfile.get_path()
    if not alvo:
        raise ValueError("Não é possível criar atalho para este tipo de endereço.")
    nome = gfile.get_basename() or "item"
    dest = _nome_unico(pai, f"{nome} - Atalho", "")
    dest.make_symbolic_link(alvo, None)
    _registrar_desfazer({
        "tipo": "criar",
        "descricao": "Desfazer criar atalho",
        "gfile": dest,
        "snapshot": _capturar_snapshot_criado(dest, pasta=False),
    })
    return dest


# ---------------------------------------------------------------------------
# Desfazer (últimas 10 operações reversíveis)
# ---------------------------------------------------------------------------

def pode_desfazer() -> bool:
    """Retorna True se houver ao menos uma operação na pilha de desfazer."""
    with _lock_desfazer:
        return bool(_pilha_desfazer)


def descricao_desfazer() -> str | None:
    """Retorna a descrição da última operação reversível, ou None."""
    with _lock_desfazer:
        if not _pilha_desfazer:
            return None
        return _pilha_desfazer[-1].get("descricao")


def desfazer() -> tuple[bool, str]:
    """Desfaz a última operação reversível apenas se for seguro.

    Síncrono e seguro para rodar fora da thread do GTK.
    Se falhar por motivo temporário, não descarta a entrada da pilha.
    Retorna (sucesso, mensagem).
    """
    with _lock_desfazer:
        if not _pilha_desfazer:
            return False, "Não há operações para desfazer."
        acao = _pilha_desfazer.pop()

    tipo = acao.get("tipo")
    try:
        if tipo == "renomear":
            novo = acao["gfile_novo"]
            nome_antigo = acao["nome_antigo"]
            if not _existe(novo):
                return False, "O item renomeado não existe mais."
            pai = novo.get_parent()
            if (
                pai is not None
                and _existe(pai.get_child(nome_antigo))
                and not _so_muda_caixa(novo, pai.get_child(nome_antigo))
            ):
                return False, f"Já existe um item chamado '{nome_antigo}'."
            novo.set_display_name(nome_antigo, None)
            return True, f"Nome restaurado para '{nome_antigo}'."

        if tipo == "mover":
            pares = acao.get("pares", [])
            restaurados = 0
            erros = []
            pendentes_temp: list[tuple[Gio.File, Gio.File]] = []
            for origem, dest in pares:
                try:
                    if not _existe(dest):
                        erros.append(f"{_nome_display(dest)}: não encontrado.")
                        continue
                    if _existe(origem):
                        erros.append(f"{_nome_display(origem)}: já existe no local original.")
                        continue
                    pai = origem.get_parent()
                    if pai is None or not _existe(pai):
                        erros.append(f"{_nome_display(origem)}: pasta original não existe mais.")
                        continue
                except GLib.Error as e:
                    erros.append(f"{_nome_display(dest)}: {_msg_erro(e)}")
                    if _eh_erro_temporario(e):
                        pendentes_temp.append((origem, dest))
                    continue
                try:
                    dest.move(
                        origem,
                        Gio.FileCopyFlags.NO_FALLBACK_FOR_MOVE | Gio.FileCopyFlags.NOFOLLOW_SYMLINKS,
                        None,
                        None,
                        None,
                    )
                    restaurados += 1
                except GLib.Error as e:
                    if e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_SUPPORTED):
                        erros_aux: list[str] = []
                        t_aux = Tarefa("mover", [dest], pai)
                        t_aux._ao_conflito = None
                        ok_aux, _ = t_aux._copiar_recursivo(dest, origem, erros_aux, apagar_origem=True)
                        if ok_aux:
                            restaurados += 1
                        else:
                            erros.extend(erros_aux or [f"{_nome_display(dest)}: {_msg_erro(e)}"])
                    else:
                        erros.append(f"{_nome_display(dest)}: {_msg_erro(e)}")
                        if _eh_erro_temporario(e):
                            pendentes_temp.append((origem, dest))
            if pendentes_temp:
                _recolocar_desfazer({**acao, "pares": pendentes_temp})
            if erros and not restaurados:
                return False, "Não foi possível desfazer: " + "; ".join(erros)
            if erros:
                return True, f"{restaurados} item(ns) restaurado(s), com avisos: " + "; ".join(erros)
            return True, "Movimentação desfeita."

        if tipo == "criar":
            alvo = acao["gfile"]
            if not _existe(alvo):
                return False, "O item criado não existe mais."
            snapshot = acao.get("snapshot")
            if snapshot is not None:
                ok_snap, motivo = _item_criado_inalterado(snapshot)
                if not ok_snap:
                    return False, f"Não é seguro desfazer: {motivo}"
            else:
                info = alvo.query_info(
                    "standard::name,standard::type,standard::size,standard::is-symlink",
                    Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,
                    None,
                )
                if not info.get_is_symlink():
                    if info.get_file_type() == Gio.FileType.DIRECTORY:
                        enumerator = alvo.enumerate_children(
                            "standard::name",
                            Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,
                            None,
                        )
                        try:
                            if enumerator.next_file(None) is not None:
                                return False, "A pasta criada não está mais vazia."
                        finally:
                            try:
                                enumerator.close(None)
                            except GLib.Error:
                                pass
                    elif int(info.get_size() or 0) != 0:
                        return False, "O arquivo criado já foi modificado."
            alvo.trash(None)
            return True, "Item enviado para a Lixeira."

        if tipo == "copiar":
            criados = acao.get("criados", [])
            enviados = 0
            erros = []
            pendentes_temp_copia: list[dict] = []
            for entry in criados:
                item = entry["gfile"] if isinstance(entry, dict) else entry
                try:
                    if not _existe(item):
                        continue
                    if isinstance(entry, dict):
                        ok_snap, motivo = _item_criado_inalterado(entry)
                        if not ok_snap:
                            erros.append(motivo)
                            continue
                    item.trash(None)
                    enviados += 1
                except GLib.Error as e:
                    erros.append(f"{_nome_display(item)}: {_msg_erro(e)}")
                    if _eh_erro_temporario(e):
                        pendentes_temp_copia.append(entry)
            if pendentes_temp_copia:
                _recolocar_desfazer({**acao, "criados": pendentes_temp_copia})
            if erros and not enviados:
                return False, "Não foi possível desfazer a cópia: " + "; ".join(erros)
            if enviados == 0:
                return False, "As cópias não existem mais."
            if erros:
                return True, f"{enviados} cópia(s) enviada(s) para a Lixeira, com avisos: " + "; ".join(erros)
            return True, "Cópia enviada para a Lixeira."

        if tipo == "lixeira":
            orig_paths = set(acao.get("orig_paths", []))
            if not orig_paths:
                return False, "Não há itens para restaurar."
            lixeira = Gio.File.new_for_uri("trash:///")
            enumerator = lixeira.enumerate_children(
                "standard::name,standard::display-name,trash::orig-path,trash::deletion-date",
                Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,
                None,
            )
            # Escolhe, para cada orig-path, o item com deletion-date mais recente
            melhores: dict[str, tuple[str, Gio.File]] = {}
            try:
                while True:
                    info = enumerator.next_file(None)
                    if info is None:
                        break
                    orig_path = info.get_attribute_as_string("trash::orig-path")
                    if orig_path not in orig_paths:
                        continue
                    data_del = info.get_attribute_as_string("trash::deletion-date") or ""
                    atual = melhores.get(orig_path)
                    if atual is None or data_del >= atual[0]:
                        melhores[orig_path] = (data_del, enumerator.get_child(info))
            finally:
                try:
                    enumerator.close(None)
                except GLib.Error:
                    pass

            restaurados = 0
            erros = []
            pendentes_temp_lix: list[str] = []
            for orig_path, (_data_del, item_lixeira) in melhores.items():
                dest = (
                    Gio.File.new_for_uri(orig_path)
                    if "://" in orig_path
                    else Gio.File.new_for_path(orig_path)
                )
                nome_orig = os.path.basename(orig_path) or _nome_display(dest)
                try:
                    if _existe(dest):
                        erros.append(f"{nome_orig}: já existe no local original.")
                        continue
                    pai = dest.get_parent()
                    if pai is None or not _existe(pai):
                        erros.append(f"{nome_orig}: pasta original não existe mais.")
                        continue
                    item_lixeira.move(
                        dest,
                        Gio.FileCopyFlags.NO_FALLBACK_FOR_MOVE | Gio.FileCopyFlags.NOFOLLOW_SYMLINKS,
                        None,
                        None,
                        None,
                    )
                    restaurados += 1
                except GLib.Error as e:
                    erros.append(f"{nome_orig}: {_msg_erro(e)}")
                    if _eh_erro_temporario(e):
                        pendentes_temp_lix.append(orig_path)
            if pendentes_temp_lix:
                _recolocar_desfazer({**acao, "orig_paths": pendentes_temp_lix})
            if erros and not restaurados:
                return False, "Não foi possível restaurar: " + "; ".join(erros)
            if restaurados == 0:
                return False, "Os itens não foram encontrados na Lixeira."
            if erros:
                return True, f"{restaurados} item(ns) restaurado(s), com avisos: " + "; ".join(erros)
            return True, "Exclusão desfeita."

        return False, "Operação não suportada para desfazer."
    except GLib.Error as e:
        if _eh_erro_temporario(e):
            _recolocar_desfazer(acao)
        if e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_SUPPORTED):
            return False, ERRO_LIXEIRA_NAO_SUPORTADA
        return False, _msg_erro(e)
    except Exception as e:
        if _eh_erro_temporario(e):
            _recolocar_desfazer(acao)
        return False, _msg_erro(e)
