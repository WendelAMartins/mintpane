#!/usr/bin/env python3
"""Preferências compartilhadas de modo claro/escuro e cor de destaque (zero daemon)."""
import json
import os
import re
import tempfile

CONFIG_PATH = os.path.expanduser("~/.config/win11-settings/aparencia.json")
ACCENT_PADRAO = "#0067c0"
MODO_PADRAO = "claro"

CORES_DESTAQUE = [
    ("#0067c0", "Azul padrão (#0067c0)"),
    ("#0099bc", "Ciano (#0099bc)"),
    ("#107c10", "Verde (#107c10)"),
    ("#744da9", "Roxo (#744da9)"),
    ("#e3008c", "Rosa (#e3008c)"),
    ("#c50f1f", "Vermelho (#c50f1f)"),
    ("#ca5010", "Laranja (#ca5010)"),
]

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def validar_cor(cor):
    if isinstance(cor, str) and _HEX_RE.match(cor.strip()):
        return cor.strip().lower()
    return ACCENT_PADRAO


def carregar(path=CONFIG_PATH):
    """Lê preferências de aparência; nunca falha mesmo se o arquivo não existir."""
    dados = {"modo": MODO_PADRAO, "cor_destaque": ACCENT_PADRAO}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            salvo = json.load(fh)
        if isinstance(salvo, dict):
            if salvo.get("modo") in ("claro", "escuro"):
                dados["modo"] = salvo["modo"]
            if salvo.get("cor_destaque"):
                dados["cor_destaque"] = validar_cor(salvo["cor_destaque"])
    except (OSError, ValueError):
        pass
    return dados


def salvar(modo=None, cor_destaque=None, path=CONFIG_PATH):
    """Grava preferências de forma atômica."""
    atual = carregar(path)
    if modo in ("claro", "escuro"):
        atual["modo"] = modo
    if cor_destaque is not None:
        atual["cor_destaque"] = validar_cor(cor_destaque)
    pasta = os.path.dirname(path)
    os.makedirs(pasta, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".aparencia-", suffix=".json", dir=pasta)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(atual, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return atual


def montar_css(css_base, css_escuro=b"", path=CONFIG_PATH):
    """Aplica cor de destaque e overrides de modo escuro sobre o CSS base (bytes)."""
    prefs = carregar(path)
    texto = css_base.decode("utf-8") if isinstance(css_base, (bytes, bytearray)) else str(css_base)
    if prefs["cor_destaque"] != ACCENT_PADRAO:
        texto = texto.replace(ACCENT_PADRAO, prefs["cor_destaque"])
        texto = texto.replace(ACCENT_PADRAO.upper(), prefs["cor_destaque"])
    if prefs["modo"] == "escuro" and css_escuro:
        escuro = css_escuro.decode("utf-8") if isinstance(css_escuro, (bytes, bytearray)) else str(css_escuro)
        if prefs["cor_destaque"] != ACCENT_PADRAO:
            escuro = escuro.replace(ACCENT_PADRAO, prefs["cor_destaque"])
            escuro = escuro.replace(ACCENT_PADRAO.upper(), prefs["cor_destaque"])
        texto = texto + "\n" + escuro
    return texto.encode("utf-8")
