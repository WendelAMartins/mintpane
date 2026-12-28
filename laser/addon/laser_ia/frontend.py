"""Ponto de entrada frontend do addon laser_ia."""

from __future__ import annotations

import logging
from typing import Any

from gi.repository import Gio, GLib, Gtk

from rayforge.core.hooks import hookimpl
from rayforge.ui_gtk.action_registry import (
    MenuPlacement,
    ToolbarPlacement,
    action_registry as global_action_registry,
)

from .painel import ControladorPainel

logger = logging.getLogger(__name__)

ADDON_NAME = "laser_ia"
ACTION_NAME = "laser_ia_painel"
ICON_NAME = "chat-message-new-symbolic"

_controlador: ControladorPainel | None = None
_acao: Gio.SimpleAction | None = None
_botao_barra: Gtk.ToggleButton | None = None
_toolbar_ref: Gtk.Box | None = None


def _sincronizar_estado_acao(visivel: bool) -> None:
    if _acao is not None:
        atual = _acao.get_state()
        if atual is None or atual.get_boolean() != visivel:
            _acao.set_state(GLib.Variant.new_boolean(visivel))


def _instalar_na_janela(main_window: Any) -> None:
    """Instala o painel lateral e o botao na barra principal."""
    global _controlador, _botao_barra, _toolbar_ref
    if _controlador is not None:
        _controlador.desmontar()
    _controlador = ControladorPainel(
        main_window, ao_mudar_visibilidade=_sincronizar_estado_acao
    )

    toolbar = getattr(main_window, "toolbar", None)
    if toolbar is not None and _botao_barra is None:
        btn = Gtk.ToggleButton()
        btn.set_child(Gtk.Image.new_from_icon_name(ICON_NAME))
        btn.set_tooltip_text("Assistente IA (Ctrl+Shift+I)")
        btn.set_action_name(f"win.{ACTION_NAME}")
        toolbar.append(btn)
        _botao_barra = btn
        _toolbar_ref = toolbar


@hookimpl
def register_actions(action_registry: Any) -> None:
    """Registra a acao no menu Ferramentas, barra e atalho Ctrl+Shift+I."""
    global _acao
    estado_inicial = bool(_controlador and _controlador.visivel())
    acao = Gio.SimpleAction.new_stateful(
        ACTION_NAME, None, GLib.Variant.new_boolean(estado_inicial)
    )

    def ao_mudar_estado(action: Gio.SimpleAction, valor: GLib.Variant) -> None:
        novo = valor.get_boolean()
        action.set_state(valor)
        if _controlador is not None and _controlador.visivel() != novo:
            _controlador.definir_visivel(novo)

    acao.connect("change-state", ao_mudar_estado)
    _acao = acao

    action_registry.register(
        action_name=ACTION_NAME,
        action=acao,
        addon_name=ADDON_NAME,
        label="Assistente IA",
        icon_name=ICON_NAME,
        shortcut="<Ctrl><Shift>i",
        menu=MenuPlacement(menu_id="tools", priority=90),
        toolbar=ToolbarPlacement(group="main", priority=90),
    )

    if _controlador is None:
        win = getattr(action_registry, "window", None)
        if win is not None and win.get_mapped():
            _instalar_na_janela(win)


@hookimpl
def main_window_ready(main_window: Any) -> None:
    """Instala o painel lateral e o botao na barra principal."""
    _instalar_na_janela(main_window)


@hookimpl
def on_unload() -> None:
    """Remove painel, botao da barra e acoes ao desativar o addon."""
    global _controlador, _acao, _botao_barra, _toolbar_ref
    logger.info("Descarregando addon laser_ia")

    if _botao_barra is not None and _toolbar_ref is not None:
        try:
            _toolbar_ref.remove(_botao_barra)
        except Exception:
            pass
    _botao_barra = None
    _toolbar_ref = None

    if _controlador is not None:
        _controlador.desmontar()
        _controlador = None

    try:
        global_action_registry.unregister_all_from_addon(ADDON_NAME)
    except Exception:
        pass
    _acao = None
