#!/usr/bin/env python3
"""
Execução segura de tarefas longas (apt/dpkg/flatpak) sem depender de pipes da janela.
Redireciona stdout+stderr para log temporário 0600 em ~/.cache/win11-settings/,
com start_new_session=True, LC_ALL=C e sem timeout. Nunca mata o processo.
"""
import os
import re
import subprocess
import tempfile
import threading
import time

LOG_DIR = os.path.expanduser("~/.cache/win11-settings")
_POLL_INTERVAL = 0.3
_LINE_SPLIT_RE = re.compile(rb"[\r\n]+")

_LOCK = threading.Lock()
_ATIVAS = 0


def ativa():
    """Retorna True se houver ao menos uma tarefa longa em execução."""
    with _LOCK:
        return _ATIVAS > 0


def _emit_lines(raw_bytes, ao_ler):
    parts = _LINE_SPLIT_RE.split(raw_bytes)
    remainder = parts[-1]
    if ao_ler is not None:
        for part in parts[:-1]:
            linha = part.decode("utf-8", errors="ignore").strip()
            if linha:
                try:
                    ao_ler(linha)
                except Exception:
                    pass
    return remainder


def executar(cmd, ao_ler=None, manter_idioma=False):
    """
    Executa `cmd` (lista) sem timeout e sem pipe ligado ao processo pai.
    `manter_idioma`: para comandos que reabrem programas da sessao (barra de
    tarefas), que herdariam LC_ALL=C e ficariam em ingles ate o proximo login.
    Retorna `(rc, texto)` com stdout+stderr combinados.
    """
    global _ATIVAS
    with _LOCK:
        _ATIVAS += 1

    log_path = None
    log_w = None
    log_r = None
    all_chunks = []
    buf = b""
    rc = 1

    try:
        os.makedirs(LOG_DIR, mode=0o700, exist_ok=True)
        fd, log_path = tempfile.mkstemp(prefix="tarefa-", suffix=".log", dir=LOG_DIR)
        try:
            os.chmod(log_path, 0o600)
        except OSError:
            pass
        log_w = os.fdopen(fd, "wb")
        log_r = open(log_path, "rb")

        env = os.environ.copy()
        if not manter_idioma:
            env["LC_ALL"] = "C"

        proc = subprocess.Popen(
            list(cmd),
            stdin=subprocess.DEVNULL,
            stdout=log_w,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env=env,
            shell=False,
        )

        while True:
            chunk = log_r.read(65536)
            if chunk:
                all_chunks.append(chunk)
                buf = _emit_lines(buf + chunk, ao_ler)
                continue

            polled = proc.poll()
            if polled is not None:
                while True:
                    tail = log_r.read(65536)
                    if not tail:
                        break
                    all_chunks.append(tail)
                    buf = _emit_lines(buf + tail, ao_ler)
                rc = polled
                break

            time.sleep(_POLL_INTERVAL)

        if buf and ao_ler is not None:
            linha = buf.decode("utf-8", errors="ignore").strip()
            if linha:
                try:
                    ao_ler(linha)
                except Exception:
                    pass

        rc = proc.wait()
    except FileNotFoundError:
        return 127, "Programa necessário não encontrado."
    except OSError as e:
        return 1, str(e)
    finally:
        if log_r is not None:
            try:
                log_r.close()
            except OSError:
                pass
        if log_w is not None:
            try:
                log_w.close()
            except OSError:
                pass
        if log_path:
            try:
                os.remove(log_path)
            except OSError:
                pass
        with _LOCK:
            _ATIVAS = max(0, _ATIVAS - 1)

    texto = b"".join(all_chunks).decode("utf-8", errors="ignore")
    return rc, texto
