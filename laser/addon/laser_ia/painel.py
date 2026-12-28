"""Painel lateral de chat de IA integrado a janela principal do Rayforge."""

from __future__ import annotations

import json
import logging
import re
import shutil
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from gi.repository import Gdk, GLib, Gtk, Pango

from . import ficha
from .cliente import ClienteLaserIA

logger = logging.getLogger(__name__)

LARGURA_PAINEL = 340
RETENCAO_DIAS = 7
MOTORES = (("claude", "Claude Code"), ("antigravity", "Antigravity"))
NIVEIS = (("rapido", "Rápido"), ("melhor", "Melhor"))
SUGESTOES = (
    "Reduzir a potência de corte para 70%",
    "Centralizar as peças na mesa",
    "Explicar as operações deste projeto",
)
RODAPE = "A IA altera o projeto, mas nunca liga o laser. Confira antes de cortar."

_RE_NEGRITO = re.compile(r"\*\*([^*\n]+)\*\*")

_CSS = """
/* o Rayforge 1.14 pinta estes textos de branco tambem no tema claro */
.expander-subtitle { color: inherit; opacity: 0.7; }
.tag.inactive {
    color: inherit;
    background-color: alpha(currentColor, 0.10);
}
.laser-ia-painel {
    border-left: 1px solid alpha(@borders, 0.9);
    background-color: @window_bg_color;
}
.laser-ia-cabecalho {
    border-bottom: 1px solid alpha(@borders, 0.7);
}
.laser-ia-rodape {
    border-top: 1px solid alpha(@borders, 0.7);
    opacity: 0.78;
}
.laser-ia-bolha {
    border-radius: 12px;
    padding: 8px 10px;
}
.laser-ia-usuario {
    background-color: alpha(@accent_bg_color, 0.2);
}
.laser-ia-assistente {
    background-color: alpha(@card_bg_color, 0.95);
    border: 1px solid alpha(@borders, 0.55);
}
.laser-ia-aviso {
    background-color: alpha(@warning_bg_color, 0.16);
    border: 1px solid alpha(@warning_color, 0.45);
}
.laser-ia-erro {
    background-color: alpha(@error_bg_color, 0.16);
    border: 1px solid alpha(@error_color, 0.45);
}
.laser-ia-sugestao {
    padding: 6px 10px;
}
.laser-ia-entrada-wrap {
    border: 1px solid alpha(@borders, 0.9);
    border-radius: 8px;
    background-color: @view_bg_color;
}
"""


def _pasta_base_dados() -> Path:
    return Path(GLib.get_user_data_dir()) / "ia-chat"


def _arquivo_preferencias() -> Path:
    return _pasta_base_dados() / "preferencias.json"


def _carregar_preferencias() -> tuple[str, str]:
    motor_padrao = MOTORES[0][0]
    nivel_padrao = NIVEIS[0][0]
    caminho = _arquivo_preferencias()
    if not caminho.is_file():
        return motor_padrao, nivel_padrao
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return motor_padrao, nivel_padrao
    motor = str(dados.get("motor", motor_padrao))
    nivel = str(dados.get("nivel", nivel_padrao))
    if motor not in {m[0] for m in MOTORES}:
        motor = motor_padrao
    if nivel not in {n[0] for n in NIVEIS}:
        nivel = nivel_padrao
    return motor, nivel


def _salvar_preferencias(motor: str, nivel: str) -> None:
    try:
        base = _pasta_base_dados()
        base.mkdir(parents=True, exist_ok=True)
        _arquivo_preferencias().write_text(
            json.dumps({"motor": motor, "nivel": nivel}, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError as e:
        logger.warning("Nao foi possivel salvar preferencias: %s", e)


def _limpar_pastas_antigas() -> None:
    """Apaga subpastas UUID de ia-chat com mais de 7 dias."""
    base = _pasta_base_dados()
    if not base.is_dir():
        return
    limite = time.time() - (RETENCAO_DIAS * 86400)
    for entrada in base.iterdir():
        if not entrada.is_dir():
            continue
        try:
            uuid.UUID(entrada.name)
        except ValueError:
            continue
        try:
            if entrada.stat().st_mtime < limite:
                shutil.rmtree(entrada, ignore_errors=True)
        except OSError:
            continue


def _aplicar_texto_ia(label: Gtk.Label, texto: str) -> None:
    """Exibe texto da IA escapado, permitindo apenas **negrito**."""
    escapado = GLib.markup_escape_text(texto)
    formatado = _RE_NEGRITO.sub(r"<b>\1</b>", escapado)
    if formatado == escapado:
        label.set_text(texto)
    else:
        label.set_markup(formatado)


def _criar_label_bolha(texto: str = "") -> Gtk.Label:
    lbl = Gtk.Label(label=texto, xalign=0.0)
    lbl.set_wrap(True)
    lbl.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    lbl.set_selectable(True)
    return lbl


class ControladorPainel:
    """Gerencia o painel lateral direito e sua integracao com a MainWindow."""

    def __init__(
        self,
        main_window: Any,
        ao_mudar_visibilidade: Callable[[bool], None] | None = None,
    ) -> None:
        self._window = main_window
        self._editor = main_window.doc_editor
        self._toast_overlay = main_window.toast_overlay
        self._ao_mudar_visibilidade = ao_mudar_visibilidade

        self._cliente = ClienteLaserIA()
        self._css_provider: Gtk.CssProvider | None = None
        self._paned: Gtk.Paned | None = None
        self._rolagens: list[tuple[Gtk.ScrolledWindow, Gtk.Widget]] = []
        self._filho_original: Gtk.Widget | None = None
        self._ja_aberto = False
        self._desmontado = False

        # Estado da conversa e do pedido
        self._pasta_trabalho: Path | None = None
        self._sessao: str = ""
        self._sessao_motor: str = ""
        self._req_id: str | None = None
        self._geracao = 0
        self._ocupado = False
        self._descartar_atual = False
        self._estado_motores: dict[str, dict[str, bool]] = {}
        self._erro_ponte: str | None = None
        self._botoes_desfazer: list[tuple[Gtk.Button, Any]] = []
        self._history_mgr_conectado: Any = None
        self._destroy_handler_id: int | None = None
        self._bloqueando_combos = False

        self._tem_preferencia_salva = _arquivo_preferencias().is_file()
        self._motor, self._nivel = _carregar_preferencias()

        self._instalar_css()
        self._raiz = self._construir_ui()
        self._instalar_na_janela()
        self._conectar_editor()
        self._destroy_handler_id = self._window.connect(
            "destroy", lambda *_: self.desmontar()
        )
        self.definir_visivel(False)

    def _instalar_css(self) -> None:
        display = Gdk.Display.get_default()
        if not display:
            return
        provider = Gtk.CssProvider()
        provider.load_from_string(_CSS)
        Gtk.StyleContext.add_provider_for_display(
            display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1
        )
        self._css_provider = provider

    def _construir_ui(self) -> Gtk.Box:
        raiz = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        raiz.set_size_request(LARGURA_PAINEL, -1)
        raiz.add_css_class("laser-ia-painel")

        # Cabecalho
        cab = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        cab.set_margin_start(10)
        cab.set_margin_end(10)
        cab.set_margin_top(8)
        cab.set_margin_bottom(8)
        cab.add_css_class("laser-ia-cabecalho")

        linha_titulo = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        titulo = Gtk.Label(label="Assistente", xalign=0.0, hexpand=True)
        titulo.add_css_class("heading")
        linha_titulo.append(titulo)

        self._btn_nova = btn_nova = Gtk.Button.new_from_icon_name("document-new-symbolic")
        btn_nova.add_css_class("flat")
        btn_nova.set_tooltip_text("Nova conversa")
        btn_nova.connect("clicked", lambda _b: self._nova_conversa())
        linha_titulo.append(btn_nova)

        btn_fechar = Gtk.Button.new_from_icon_name("window-close-symbolic")
        btn_fechar.add_css_class("flat")
        btn_fechar.set_tooltip_text("Fechar painel")
        btn_fechar.connect("clicked", lambda _b: self.definir_visivel(False))
        linha_titulo.append(btn_fechar)
        cab.append(linha_titulo)

        linha_combos = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._combo_motor = Gtk.DropDown.new_from_strings(
            [rotulo for _, rotulo in MOTORES]
        )
        self._combo_motor.set_hexpand(True)
        self._combo_nivel = Gtk.DropDown.new_from_strings(
            [rotulo for _, rotulo in NIVEIS]
        )
        self._bloqueando_combos = True
        self._combo_motor.set_selected(
            next(
                (i for i, (c, _) in enumerate(MOTORES) if c == self._motor), 0
            )
        )
        self._combo_nivel.set_selected(
            next(
                (i for i, (c, _) in enumerate(NIVEIS) if c == self._nivel), 0
            )
        )
        self._bloqueando_combos = False
        self._combo_motor.connect(
            "notify::selected", self._ao_mudar_preferencia
        )
        self._combo_nivel.connect(
            "notify::selected", self._ao_mudar_preferencia
        )
        linha_combos.append(self._combo_motor)
        linha_combos.append(self._combo_nivel)
        cab.append(linha_combos)
        raiz.append(cab)

        # Cartao de status (login / ponte ausente)
        self._box_status = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=6
        )
        self._box_status.set_margin_start(10)
        self._box_status.set_margin_end(10)
        self._box_status.set_margin_top(8)
        self._box_status.set_visible(False)
        raiz.append(self._box_status)

        # Area da conversa
        self._scroll = Gtk.ScrolledWindow()
        self._scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._scroll.set_vexpand(True)

        self._mensagens = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=8
        )
        self._mensagens.set_margin_start(10)
        self._mensagens.set_margin_end(10)
        self._mensagens.set_margin_top(10)
        self._mensagens.set_margin_bottom(10)
        self._scroll.set_child(self._mensagens)
        raiz.append(self._scroll)

        # Indicador de progresso ("acao" + spinner + Parar)
        self._barra_acao = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL, spacing=6
        )
        self._barra_acao.set_margin_start(10)
        self._barra_acao.set_margin_end(10)
        self._barra_acao.set_margin_bottom(6)
        self._spinner = Gtk.Spinner()
        self._lbl_acao = Gtk.Label(
            label="Trabalhando...", xalign=0.0, hexpand=True
        )
        self._lbl_acao.add_css_class("dim-label")
        self._lbl_acao.set_ellipsize(Pango.EllipsizeMode.END)
        self._btn_parar = Gtk.Button(label="Parar")
        self._btn_parar.add_css_class("destructive-action")
        self._btn_parar.connect("clicked", lambda _b: self._cancelar_pedido())
        self._barra_acao.append(self._spinner)
        self._barra_acao.append(self._lbl_acao)
        self._barra_acao.append(self._btn_parar)
        self._barra_acao.set_visible(False)
        raiz.append(self._barra_acao)

        # Entrada multilinha
        box_entrada = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL, spacing=6
        )
        box_entrada.set_margin_start(10)
        box_entrada.set_margin_end(10)
        box_entrada.set_margin_bottom(8)

        scroll_entrada = Gtk.ScrolledWindow()
        scroll_entrada.set_policy(
            Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC
        )
        scroll_entrada.set_min_content_height(52)
        scroll_entrada.set_max_content_height(120)
        scroll_entrada.set_hexpand(True)
        scroll_entrada.add_css_class("laser-ia-entrada-wrap")

        self._entrada = Gtk.TextView()
        self._entrada.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._entrada.set_top_margin(6)
        self._entrada.set_bottom_margin(6)
        self._entrada.set_left_margin(8)
        self._entrada.set_right_margin(8)
        self._entrada.set_tooltip_text(
            "Enter envia • Shift+Enter nova linha"
        )
        ctrl_tecla = Gtk.EventControllerKey()
        ctrl_tecla.connect("key-pressed", self._ao_pressionar_tecla)
        self._entrada.add_controller(ctrl_tecla)
        scroll_entrada.set_child(self._entrada)
        box_entrada.append(scroll_entrada)

        self._btn_enviar = Gtk.Button(label="Enviar")
        self._btn_enviar.add_css_class("suggested-action")
        self._btn_enviar.set_valign(Gtk.Align.END)
        self._btn_enviar.connect("clicked", lambda _b: self._enviar_entrada())
        box_entrada.append(self._btn_enviar)
        raiz.append(box_entrada)

        # Rodape fixo
        rodape = Gtk.Label(label=RODAPE, xalign=0.5)
        rodape.set_wrap(True)
        rodape.set_justify(Gtk.Justification.CENTER)
        rodape.add_css_class("caption")
        rodape.add_css_class("laser-ia-rodape")
        rodape.set_margin_start(10)
        rodape.set_margin_end(10)
        rodape.set_margin_top(6)
        rodape.set_margin_bottom(8)
        raiz.append(rodape)

        self._mostrar_sugestoes()
        return raiz

    def _instalar_na_janela(self) -> None:
        filho = self._toast_overlay.get_child()
        if filho is None:
            logger.warning("toast_overlay sem filho para reparentar")
            return
        self._filho_original = filho
        self._toast_overlay.set_child(None)

        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.set_resize_start_child(True)
        paned.set_resize_end_child(False)
        paned.set_shrink_start_child(False)
        paned.set_shrink_end_child(False)
        paned.set_start_child(filho)
        paned.set_end_child(self._raiz)
        self._toast_overlay.set_child(paned)
        self._paned = paned

        # Em 1366 px, a barra e o painel de baixo somados ao assistente nao
        # cabem; so eles rolam de lado, o resto da janela fica inteiro na tela.
        inferior = getattr(self._window, "bottom_panel", None)
        for alvo in (
            getattr(self._window, "toolbar", None),
            getattr(inferior, "dock_layout", None),
        ):
            self._tornar_rolavel(alvo)

    def _tornar_rolavel(self, alvo: Gtk.Widget | None) -> None:
        caixa = alvo.get_parent() if alvo is not None else None
        if not isinstance(caixa, Gtk.Box):
            return
        antes = alvo.get_prev_sibling()
        caixa.remove(alvo)
        rolagem = Gtk.ScrolledWindow()
        rolagem.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        rolagem.set_kinetic_scrolling(False)
        rolagem.set_child(alvo)
        caixa.insert_child_after(rolagem, antes)
        self._rolagens.append((rolagem, alvo))

    def _desfazer_rolaveis(self) -> None:
        for rolagem, alvo in self._rolagens:
            caixa = rolagem.get_parent()
            visor = alvo.get_parent()
            if not isinstance(caixa, Gtk.Box) or visor is None:
                continue
            antes = rolagem.get_prev_sibling()
            if isinstance(visor, Gtk.Viewport):
                visor.set_child(None)
            else:
                rolagem.set_child(None)
            caixa.remove(rolagem)
            caixa.insert_child_after(alvo, antes)
        self._rolagens.clear()

    def _conectar_editor(self) -> None:
        self._editor.document_changed.connect(self._ao_trocar_documento)
        self._reconectar_history_manager()

    def _reconectar_history_manager(self) -> None:
        if self._history_mgr_conectado is not None:
            try:
                self._history_mgr_conectado.changed.disconnect(
                    self._ao_mudar_historico
                )
            except Exception:
                pass
        hm = self._editor.history_manager
        self._history_mgr_conectado = hm
        hm.changed.connect(self._ao_mudar_historico)
        self._atualizar_botoes_desfazer()

    def desmontar(self) -> None:
        """Desfaz todas as alteracoes na janela e libera recursos."""
        if self._desmontado:
            return
        self._desmontado = True
        self._cancelar_pedido()
        self._cliente.fechar()

        if self._destroy_handler_id is not None:
            try:
                self._window.disconnect(self._destroy_handler_id)
            except Exception:
                pass
            self._destroy_handler_id = None

        try:
            self._editor.document_changed.disconnect(self._ao_trocar_documento)
        except Exception:
            pass
        if self._history_mgr_conectado is not None:
            try:
                self._history_mgr_conectado.changed.disconnect(
                    self._ao_mudar_historico
                )
            except Exception:
                pass
            self._history_mgr_conectado = None

        self._desfazer_rolaveis()
        if self._paned is not None and self._filho_original is not None:
            self._paned.set_start_child(None)
            self._paned.set_end_child(None)
            self._toast_overlay.set_child(self._filho_original)
        self._paned = None
        self._filho_original = None

        if self._css_provider is not None:
            display = Gdk.Display.get_default()
            if display:
                Gtk.StyleContext.remove_provider_for_display(
                    display, self._css_provider
                )
            self._css_provider = None

    def visivel(self) -> bool:
        return bool(self._raiz.get_visible())

    def definir_visivel(self, ativo: bool) -> None:
        self._raiz.set_visible(ativo)
        if ativo:
            if not self._ja_aberto:
                self._ja_aberto = True
                _limpar_pastas_antigas()
                self._consultar_estado()
            GLib.idle_add(self._ajustar_posicao_paned)
            self._entrada.grab_focus()
        if self._ao_mudar_visibilidade is not None:
            self._ao_mudar_visibilidade(ativo)

    def _ajustar_posicao_paned(self) -> bool:
        if self._desmontado or self._paned is None or not self.visivel():
            return GLib.SOURCE_REMOVE
        largura = self._paned.get_width()
        if largura > LARGURA_PAINEL + 200:
            self._paned.set_position(largura - LARGURA_PAINEL)
        return GLib.SOURCE_REMOVE

    def _ao_mudar_preferencia(self, *_args: Any) -> None:
        if self._bloqueando_combos:
            return
        idx_m = self._combo_motor.get_selected()
        idx_n = self._combo_nivel.get_selected()
        if 0 <= idx_m < len(MOTORES):
            self._motor = MOTORES[idx_m][0]
        if 0 <= idx_n < len(NIVEIS):
            self._nivel = NIVEIS[idx_n][0]
        self._tem_preferencia_salva = True
        _salvar_preferencias(self._motor, self._nivel)
        self._atualizar_cartao_status()

    def _consultar_estado(self) -> None:
        def apos(dados: dict[str, Any] | None, erro: str | None) -> None:
            if self._desmontado:
                return
            if erro or dados is None:
                self._erro_ponte = erro
                self._estado_motores = {}
            else:
                self._erro_ponte = None
                self._estado_motores = dados
                if not self._tem_preferencia_salva:
                    claude = dados.get("claude") or {}
                    agy = dados.get("antigravity") or {}
                    if not claude.get("conectado", False) and agy.get(
                        "conectado", False
                    ):
                        self._motor = "antigravity"
                        self._bloqueando_combos = True
                        self._combo_motor.set_selected(
                            next(
                                (
                                    i
                                    for i, (c, _) in enumerate(MOTORES)
                                    if c == self._motor
                                ),
                                0,
                            )
                        )
                        self._bloqueando_combos = False
                    self._tem_preferencia_salva = True
            self._atualizar_cartao_status()

        self._cliente.estado(apos)

    def _atualizar_cartao_status(self) -> None:
        filho = self._box_status.get_first_child()
        while filho is not None:
            prox = filho.get_next_sibling()
            self._box_status.remove(filho)
            filho = prox

        if self._erro_ponte:
            self._box_status.append(
                self._criar_cartao_mensagem(
                    self._erro_ponte,
                    "laser-ia-erro",
                    [("Tentar novamente", self._consultar_estado, False)],
                )
            )
            self._box_status.set_visible(True)
            return

        info = self._estado_motores.get(self._motor)
        if not info:
            self._box_status.set_visible(False)
            return

        nome_motor = dict(MOTORES).get(self._motor, self._motor)
        if not info.get("instalado", False):
            self._box_status.append(
                self._criar_cartao_mensagem(
                    f"{nome_motor} não está instalado neste computador.",
                    "laser-ia-aviso",
                    [("Verificar novamente", self._consultar_estado, False)],
                )
            )
            self._box_status.set_visible(True)
            return

        if not info.get("conectado", False):
            self._box_status.append(
                self._criar_cartao_mensagem(
                    f"Entre no {nome_motor} para começar.",
                    "laser-ia-aviso",
                    [
                        ("Entrar", self._ao_clicar_entrar, True),
                        ("Já entrei", self._consultar_estado, False),
                    ],
                )
            )
            self._box_status.set_visible(True)
            return

        self._box_status.set_visible(False)

    def _ao_clicar_entrar(self) -> None:
        def apos(erro: str | None) -> None:
            if self._desmontado or not erro:
                return
            self._adicionar_bolha_texto(erro, "laser-ia-erro")

        self._cliente.entrar(self._motor, apos)

    def _criar_cartao_mensagem(
        self,
        texto: str,
        classe_css: str,
        acoes: list[tuple[str, Callable[[], None], bool]],
    ) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.add_css_class("laser-ia-bolha")
        box.add_css_class(classe_css)
        box.append(_criar_label_bolha(texto))
        if acoes:
            linha = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            for rotulo, callback, destaque in acoes:
                btn = Gtk.Button(label=rotulo)
                if destaque:
                    btn.add_css_class("suggested-action")
                btn.connect("clicked", lambda _b, cb=callback: cb())
                linha.append(btn)
            box.append(linha)
        return box

    def _limpar_mensagens(self) -> None:
        filho = self._mensagens.get_first_child()
        while filho is not None:
            prox = filho.get_next_sibling()
            self._mensagens.remove(filho)
            filho = prox
        self._botoes_desfazer.clear()

    def _mostrar_sugestoes(self) -> None:
        self._limpar_mensagens()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_valign(Gtk.Align.START)
        intro = Gtk.Label(
            label="Como posso ajudar no projeto?",
            xalign=0.0,
        )
        intro.add_css_class("dim-label")
        box.append(intro)
        for texto in SUGESTOES:
            btn = Gtk.Button()
            btn.add_css_class("laser-ia-sugestao")
            lbl = Gtk.Label(label=texto, xalign=0.0)
            lbl.set_wrap(True)
            btn.set_child(lbl)
            btn.connect("clicked", lambda _b, t=texto: self._enviar_texto(t))
            box.append(btn)
        self._mensagens.append(box)

    def _remover_sugestoes_se_houver(self) -> None:
        if not self._pasta_trabalho and not self._ocupado:
            primeiro = self._mensagens.get_first_child()
            if primeiro is not None and not primeiro.has_css_class(
                "laser-ia-bolha"
            ):
                self._limpar_mensagens()

    def _nova_conversa(self) -> None:
        self._geracao += 1
        if self._ocupado:
            self._cancelar_pedido()
        self._req_id = None
        self._descartar_atual = False
        self._definir_ocupado(False)
        self._pasta_trabalho = None
        self._sessao = ""
        self._sessao_motor = ""
        self._mostrar_sugestoes()

    def _ao_pressionar_tecla(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if state & Gdk.ModifierType.SHIFT_MASK:
                return False
            self._enviar_entrada()
            return True
        return False

    def _enviar_entrada(self) -> None:
        buf = self._entrada.get_buffer()
        inicio, fim = buf.get_bounds()
        texto = buf.get_text(inicio, fim, False).strip()
        if not texto:
            return
        if self._enviar_texto(texto):
            buf.set_text("")

    def _enviar_texto(self, pergunta: str) -> bool:
        if self._ocupado or self._desmontado:
            return False
        if self._erro_ponte:
            self._consultar_estado()
            return False

        info = self._estado_motores.get(self._motor)
        if info and (
            not info.get("instalado", False)
            or not info.get("conectado", False)
        ):
            self._atualizar_cartao_status()
            return False

        self._remover_sugestoes_se_houver()
        doc_inicio = self._editor.doc

        if self._pasta_trabalho is None:
            pasta = _pasta_base_dados() / str(uuid.uuid4())
            pasta.mkdir(parents=True, exist_ok=True)
            self._pasta_trabalho = pasta
            self._sessao = ""
            self._sessao_motor = ""

        # Trocar de motor na mesma conversa inicia nova sessao
        if self._sessao_motor and self._sessao_motor != self._motor:
            self._sessao = ""
            self._sessao_motor = ""

        pasta = self._pasta_trabalho
        try:
            original = ficha.exportar(self._editor, pasta)
        except Exception as e:
            logger.exception("Erro ao exportar ficha do projeto")
            self._adicionar_bolha_texto(
                f"Não foi possível preparar o projeto: {e}", "laser-ia-erro"
            )
            return False

        self._adicionar_bolha_usuario(pergunta)
        lbl_resp, box_resp = self._adicionar_bolha_assistente("")
        box_resp.set_visible(False)

        self._definir_ocupado(True, "Trabalhando...")
        self._descartar_atual = False
        geracao = self._geracao
        buffer_texto: list[str] = []
        motor_usado = self._motor

        def ao_iniciar(req_id: str | None, erro: str | None) -> None:
            if self._desmontado or geracao != self._geracao:
                if req_id:
                    self._cliente.cancelar(req_id)
                return
            if erro or not req_id:
                self._definir_ocupado(False)
                if box_resp.get_parent() is self._mensagens:
                    self._mensagens.remove(box_resp)
                self._adicionar_bolha_texto(
                    erro or "Não foi possível iniciar o pedido.",
                    "laser-ia-erro",
                )
                return
            self._req_id = req_id

        def ao_evento(tipo: str, dados: dict[str, Any]) -> None:
            if self._desmontado or geracao != self._geracao:
                return
            if tipo == "sessao":
                sid = str(dados.get("sessao", "")).strip()
                if sid:
                    self._sessao = sid
                    self._sessao_motor = motor_usado
            elif tipo == "acao":
                texto_acao = str(dados.get("texto", "")).strip()
                if texto_acao:
                    self._lbl_acao.set_text(texto_acao)
            elif tipo == "texto":
                delta = str(dados.get("delta", ""))
                if delta:
                    buffer_texto.append(delta)
                    lbl_resp.set_text("".join(buffer_texto))
                    box_resp.set_visible(True)
                    self._rolar_para_fim()
            elif tipo == "fim":
                self._req_id = None
                self._definir_ocupado(False)
                self._tratar_fim(
                    dados,
                    doc_inicio,
                    pasta,
                    original,
                    motor_usado,
                    lbl_resp,
                    box_resp,
                    "".join(buffer_texto),
                )

        self._cliente.enviar(
            motor_usado,
            self._nivel,
            str(pasta),
            pergunta,
            self._sessao,
            ao_evento,
            ao_iniciar,
        )
        return True

    def _tratar_fim(
        self,
        dados: dict[str, Any],
        doc_inicio: Any,
        pasta: Path,
        original: dict[str, Any],
        motor_usado: str,
        lbl_resp: Gtk.Label,
        box_resp: Gtk.Box,
        texto_acumulado: str,
    ) -> None:
        resposta = str(dados.get("resposta", "") or texto_acumulado).strip()
        if resposta:
            _aplicar_texto_ia(lbl_resp, resposta)
            box_resp.set_visible(True)
        elif not box_resp.get_visible():
            if box_resp.get_parent() is self._mensagens:
                self._mensagens.remove(box_resp)

        if self._descartar_atual or self._editor.doc is not doc_inicio:
            self._adicionar_bolha_texto(
                "Projeto trocado durante o pedido; alterações descartadas.",
                "laser-ia-aviso",
            )
            return

        if dados.get("cancelado"):
            self._adicionar_bolha_texto("Pedido cancelado.", "laser-ia-aviso")
            return

        if dados.get("precisa_entrar"):
            self._estado_motores[motor_usado] = {
                "instalado": True,
                "conectado": False,
            }
            self._atualizar_cartao_status()
            return

        if not dados.get("ok"):
            erro = str(dados.get("erro", "")).strip() or "Erro ao processar."
            self._adicionar_bolha_texto(erro, "laser-ia-erro")
            return

        try:
            plano = ficha.propor(self._editor, original, pasta)
        except Exception as e:
            logger.exception("Erro ao validar mudancas da ficha")
            self._adicionar_bolha_texto(
                f"Não foi possível validar as alterações: {e}",
                "laser-ia-erro",
            )
            return

        if plano.erro:
            self._adicionar_bolha_texto(plano.erro, "laser-ia-erro")
            return

        if plano.vazio:
            if plano.recusadas:
                self._adicionar_bolha_resumo([], plano.recusadas, None)
            return

        try:
            houve_conflito = ficha.conflito(self._editor, original)
        except Exception:
            houve_conflito = False

        if houve_conflito:
            self._perguntar_conflito(doc_inicio, plano)
            return

        self._aplicar_plano(doc_inicio, plano)

    def _perguntar_conflito(self, doc_inicio: Any, plano: Any) -> None:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.add_css_class("laser-ia-bolha")
        box.add_css_class("laser-ia-aviso")
        box.append(
            _criar_label_bolha(
                "O projeto mudou enquanto a IA trabalhava. "
                "Deseja aplicar as alterações mesmo assim?"
            )
        )
        if plano.mudancas:
            resumo = "\n".join(f"• {m}" for m in plano.mudancas)
            box.append(_criar_label_bolha(resumo))

        linha = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        btn_aplicar = Gtk.Button(label="Aplicar mesmo assim")
        btn_aplicar.add_css_class("suggested-action")
        btn_descartar = Gtk.Button(label="Descartar")

        def aplicar(_b: Gtk.Button) -> None:
            linha.set_visible(False)
            if self._editor.doc is not doc_inicio:
                self._adicionar_bolha_texto(
                    "Projeto trocado; alterações descartadas.",
                    "laser-ia-aviso",
                )
                return
            self._aplicar_plano(doc_inicio, plano)

        def descartar(_b: Gtk.Button) -> None:
            linha.set_visible(False)
            self._adicionar_bolha_texto(
                "Alterações descartadas.", "laser-ia-aviso"
            )

        btn_aplicar.connect("clicked", aplicar)
        btn_descartar.connect("clicked", descartar)
        linha.append(btn_aplicar)
        linha.append(btn_descartar)
        box.append(linha)
        self._mensagens.append(box)
        self._rolar_para_fim()

    def _aplicar_plano(self, doc_inicio: Any, plano: Any) -> None:
        if self._editor.doc is not doc_inicio:
            self._adicionar_bolha_texto(
                "Projeto trocado; alterações descartadas.", "laser-ia-aviso"
            )
            return

        def ao_terminar(erro: str | None, comando: Any) -> None:
            if self._desmontado:
                return
            self._definir_ocupado(False)
            if erro:
                self._adicionar_bolha_texto(erro, "laser-ia-erro")
                return
            self._adicionar_bolha_resumo(
                plano.mudancas, plano.recusadas, comando
            )

        self._definir_ocupado(
            True, "Aplicando alterações...", mostrar_parar=False
        )
        try:
            ficha.aplicar(self._editor, plano, ao_terminar)
        except Exception as e:
            self._definir_ocupado(False)
            logger.exception("Erro ao aplicar plano")
            self._adicionar_bolha_texto(
                f"Não foi possível aplicar as alterações: {e}",
                "laser-ia-erro",
            )

    def _adicionar_bolha_resumo(
        self,
        mudancas: list[str],
        recusadas: list[str],
        comando: Any,
    ) -> None:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.add_css_class("laser-ia-bolha")
        box.add_css_class("laser-ia-assistente")

        if mudancas:
            cab = Gtk.Label(label="Alterações aplicadas:", xalign=0.0)
            cab.add_css_class("heading")
            box.append(cab)
            box.append(_criar_label_bolha("\n".join(f"• {m}" for m in mudancas)))

        if recusadas:
            cab_r = Gtk.Label(label="Recusadas:", xalign=0.0)
            cab_r.add_css_class("dim-label")
            box.append(cab_r)
            box.append(
                _criar_label_bolha("\n".join(f"• {r}" for r in recusadas))
            )

        if comando is not None:
            btn = Gtk.Button(label="Desfazer")
            btn.set_halign(Gtk.Align.START)
            btn.connect("clicked", lambda _b: self._desfazer_comando(comando))
            box.append(btn)
            self._botoes_desfazer.append((btn, comando))
            self._atualizar_botoes_desfazer()

        self._mensagens.append(box)
        self._rolar_para_fim()

    def _desfazer_comando(self, comando: Any) -> None:
        hm = self._editor.history_manager
        if hm.undo_stack and hm.undo_stack[-1] is comando:
            hm.undo()

    def _ao_mudar_historico(self, *_args: Any, **_kwargs: Any) -> None:
        self._atualizar_botoes_desfazer()

    def _atualizar_botoes_desfazer(self) -> None:
        hm = self._editor.history_manager
        topo = hm.undo_stack[-1] if hm.undo_stack else None
        for btn, cmd in self._botoes_desfazer:
            btn.set_sensitive(topo is cmd)

    def _ao_trocar_documento(self, *_args: Any, **_kwargs: Any) -> None:
        if self._ocupado:
            self._descartar_atual = True
            self._cancelar_pedido()
        self._pasta_trabalho = None
        self._sessao = ""
        self._sessao_motor = ""
        self._reconectar_history_manager()

    def _cancelar_pedido(self) -> None:
        self._cliente.cancelar_atual()

    def _definir_ocupado(
        self, ocupado: bool, acao: str = "", mostrar_parar: bool = True
    ) -> None:
        self._ocupado = ocupado
        self._btn_enviar.set_sensitive(not ocupado)
        self._btn_parar.set_visible(mostrar_parar if ocupado else True)
        # aplicando (sem Parar): nao da para abandonar no meio
        self._btn_nova.set_sensitive(not ocupado or mostrar_parar)
        self._barra_acao.set_visible(ocupado)
        if ocupado:
            self._lbl_acao.set_text(acao or "Trabalhando...")
            self._spinner.start()
        else:
            self._spinner.stop()

    def _adicionar_bolha_usuario(self, texto: str) -> None:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.add_css_class("laser-ia-bolha")
        box.add_css_class("laser-ia-usuario")
        box.set_halign(Gtk.Align.END)
        box.set_margin_start(36)
        box.append(_criar_label_bolha(texto))
        self._mensagens.append(box)
        self._rolar_para_fim()

    def _adicionar_bolha_assistente(
        self, texto: str
    ) -> tuple[Gtk.Label, Gtk.Box]:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.add_css_class("laser-ia-bolha")
        box.add_css_class("laser-ia-assistente")
        box.set_halign(Gtk.Align.FILL)
        box.set_margin_end(16)
        lbl = _criar_label_bolha(texto)
        box.append(lbl)
        self._mensagens.append(box)
        self._rolar_para_fim()
        return lbl, box

    def _adicionar_bolha_texto(self, texto: str, classe_css: str) -> None:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.add_css_class("laser-ia-bolha")
        box.add_css_class(classe_css)
        box.append(_criar_label_bolha(texto))
        self._mensagens.append(box)
        self._rolar_para_fim()

    def _rolar_para_fim(self) -> None:
        def rolar() -> bool:
            if self._desmontado:
                return GLib.SOURCE_REMOVE
            adj = self._scroll.get_vadjustment()
            adj.set_value(max(0.0, adj.get_upper() - adj.get_page_size()))
            return GLib.SOURCE_REMOVE

        GLib.idle_add(rolar)
