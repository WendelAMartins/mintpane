"""Cliente D-Bus assincrono para conversar com a ponte win11-laser-ia."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

from gi.repository import Gio, GLib

logger = logging.getLogger(__name__)

BUS_NAME = "br.win11.LaserIA"
OBJ_PATH = "/br/win11/LaserIA"
IFACE = "br.win11.LaserIA"

ERRO_PONTE_AUSENTE = (
    "A ponte do assistente não foi encontrada ou não respondeu. "
    "Verifique se o serviço win11-laser-ia está instalado."
)


def _mensagem_erro_dbus(erro: Exception) -> str:
    """Converte erros D-Bus em mensagem amigavel em portugues."""
    texto = str(erro)
    if any(
        chave in texto
        for chave in (
            "ServiceUnknown",
            "NameHasNoOwner",
            "NoReply",
            "Disconnected",
            "org.freedesktop.DBus.Error.Spawn",
        )
    ):
        return ERRO_PONTE_AUSENTE
    # Remove prefixo tecnico GDBus.Error:... quando existir
    if ": " in texto:
        return texto.rsplit(": ", 1)[-1].strip() or ERRO_PONTE_AUSENTE
    return texto or ERRO_PONTE_AUSENTE


class ClienteLaserIA:
    """Cliente assincrono no barramento de sessao para br.win11.LaserIA."""

    def __init__(self) -> None:
        self._bus: Gio.DBusConnection | None = None
        self._conectando = False
        self._fila_conexao: list[
            Callable[[Gio.DBusConnection | None, str | None], None]
        ] = []
        self._sub_id: int = 0
        self._fechado = False

        # Estado do pedido em andamento (para filtrar sinais por id)
        self._req_id: str | None = None
        self._aguardando_id = False
        self._cancelar_pendente = False
        self._pedido_seq = 0
        self._buffer_pre_id: list[tuple[str, str, str]] = []
        self._ao_evento: Callable[[str, dict[str, Any]], None] | None = None

    def fechar(self) -> None:
        """Cancela a assinatura do sinal e impede novos callbacks."""
        self._fechado = True
        self._fila_conexao.clear()
        bus = self._bus
        req_id = self._req_id
        aguardando = self._aguardando_id
        self._limpar_pedido()
        if req_id and bus is not None:
            self._enviar_cancelar(bus, req_id)
        elif aguardando:
            self._cancelar_pendente = True
        if bus is not None and self._sub_id:
            try:
                bus.signal_unsubscribe(self._sub_id)
            except GLib.Error:
                pass
            self._sub_id = 0

    def _limpar_pedido(self) -> None:
        self._req_id = None
        self._aguardando_id = False
        self._cancelar_pendente = False
        self._buffer_pre_id.clear()
        self._ao_evento = None

    def _enviar_cancelar(self, bus: Gio.DBusConnection, req_id: str) -> None:
        """Envia Cancelar(req_id) diretamente na conexao, mesmo apos fechar."""
        params = GLib.Variant("(s)", (req_id,))

        def apos(conn: Gio.DBusConnection, res: Gio.AsyncResult) -> None:
            try:
                conn.call_finish(res)
            except GLib.Error:
                pass

        bus.call(
            BUS_NAME,
            OBJ_PATH,
            IFACE,
            "Cancelar",
            params,
            None,
            Gio.DBusCallFlags.NONE,
            10_000,
            None,
            apos,
        )

    def _garantir_bus(
        self,
        callback: Callable[[Gio.DBusConnection | None, str | None], None],
    ) -> None:
        if self._fechado:
            return
        if self._bus is not None:
            callback(self._bus, None)
            return
        self._fila_conexao.append(callback)
        if self._conectando:
            return
        self._conectando = True
        Gio.bus_get(Gio.BusType.SESSION, None, self._ao_obter_bus)

    def _ao_obter_bus(self, _source: Any, resultado: Gio.AsyncResult) -> None:
        self._conectando = False
        if self._fechado:
            return
        try:
            bus = Gio.bus_get_finish(resultado)
        except GLib.Error as e:
            logger.warning("Falha ao conectar no D-Bus de sessao: %s", e)
            erro = _mensagem_erro_dbus(e)
            fila = self._fila_conexao[:]
            self._fila_conexao.clear()
            for cb in fila:
                cb(None, erro)
            return

        self._bus = bus
        self._sub_id = bus.signal_subscribe(
            BUS_NAME,
            IFACE,
            "Evento",
            OBJ_PATH,
            None,
            Gio.DBusSignalFlags.NONE,
            self._ao_receber_sinal,
        )
        fila = self._fila_conexao[:]
        self._fila_conexao.clear()
        for cb in fila:
            cb(bus, None)

    def _chamar(
        self,
        metodo: str,
        params: GLib.Variant | None,
        tipo_retorno: GLib.VariantType | None,
        timeout_ms: int,
        callback: Callable[[GLib.Variant | None, str | None], None],
    ) -> None:
        def apos_bus(
            bus: Gio.DBusConnection | None, erro: str | None
        ) -> None:
            if self._fechado:
                return
            if bus is None:
                callback(None, erro or ERRO_PONTE_AUSENTE)
                return

            def apos_chamada(
                conn: Gio.DBusConnection, res: Gio.AsyncResult
            ) -> None:
                if self._fechado:
                    if metodo == "Enviar":
                        try:
                            valor = conn.call_finish(res)
                            req_id = str(valor.unpack()[0])
                        except (GLib.Error, IndexError, TypeError):
                            return
                        self._cancelar_pendente = False
                        self._enviar_cancelar(conn, req_id)
                    return
                try:
                    valor = conn.call_finish(res)
                except GLib.Error as e:
                    callback(None, _mensagem_erro_dbus(e))
                    return
                callback(valor, None)

            bus.call(
                BUS_NAME,
                OBJ_PATH,
                IFACE,
                metodo,
                params,
                tipo_retorno,
                Gio.DBusCallFlags.NONE,
                timeout_ms,
                None,
                apos_chamada,
            )

        self._garantir_bus(apos_bus)

    def estado(
        self, ao_terminar: Callable[[dict[str, Any] | None, str | None], None]
    ) -> None:
        """Consulta instalacao e login dos motores na ponte."""

        def apos(valor: GLib.Variant | None, erro: str | None) -> None:
            if erro or valor is None:
                ao_terminar(None, erro or ERRO_PONTE_AUSENTE)
                return
            try:
                bruto = valor.unpack()[0]
                dados = json.loads(bruto)
            except (IndexError, TypeError, ValueError) as e:
                logger.warning("Resposta invalida de Estado(): %s", e)
                ao_terminar(None, "Resposta inválida da ponte do assistente.")
                return
            if not isinstance(dados, dict):
                ao_terminar(None, "Resposta inválida da ponte do assistente.")
                return
            ao_terminar(dados, None)

        self._chamar(
            "Estado",
            None,
            GLib.VariantType.new("(s)"),
            15_000,
            apos,
        )

    def enviar(
        self,
        motor: str,
        nivel: str,
        trabalho: str,
        pergunta: str,
        sessao: str,
        ao_evento: Callable[[str, dict[str, Any]], None],
        ao_iniciar: Callable[[str | None, str | None], None],
    ) -> None:
        """Envia uma pergunta e entrega apenas eventos daquele id."""
        self._limpar_pedido()
        self._pedido_seq += 1
        seq = self._pedido_seq
        self._aguardando_id = True
        self._ao_evento = ao_evento

        params = GLib.Variant(
            "(sssss)", (motor, nivel, trabalho, pergunta, sessao)
        )

        def apos(valor: GLib.Variant | None, erro: str | None) -> None:
            if seq != self._pedido_seq:
                if valor is not None and not erro:
                    try:
                        req_id_antigo = str(valor.unpack()[0])
                    except (IndexError, TypeError):
                        return
                    self.cancelar(req_id_antigo)
                return

            if erro or valor is None:
                self._limpar_pedido()
                ao_iniciar(None, erro or ERRO_PONTE_AUSENTE)
                return
            try:
                req_id = str(valor.unpack()[0])
            except (IndexError, TypeError):
                self._limpar_pedido()
                ao_iniciar(None, "Resposta inválida da ponte ao enviar.")
                return

            cancelar_pendente = self._cancelar_pendente
            self._cancelar_pendente = False
            self._aguardando_id = False
            self._req_id = req_id
            if cancelar_pendente:
                self.cancelar(req_id)
            ao_iniciar(req_id, None)

            # Entrega eventos que chegaram antes do retorno do id
            pendentes = self._buffer_pre_id[:]
            self._buffer_pre_id.clear()
            for sig_id, tipo, bruto in pendentes:
                if sig_id == req_id:
                    self._despachar_evento(tipo, bruto)

        self._chamar(
            "Enviar",
            params,
            GLib.VariantType.new("(s)"),
            30_000,
            apos,
        )

    def cancelar_atual(self) -> None:
        """Cancela o pedido atual, mesmo se Enviar ainda aguarda o id."""
        if self._req_id:
            self.cancelar(self._req_id)
        elif self._aguardando_id:
            self._cancelar_pendente = True

    def cancelar(self, req_id: str) -> None:
        """Pede o cancelamento do pedido informado."""
        if not req_id:
            return
        params = GLib.Variant("(s)", (req_id,))
        self._chamar("Cancelar", params, None, 10_000, lambda _v, _e: None)

    def entrar(
        self,
        motor: str,
        ao_terminar: Callable[[str | None], None] | None = None,
    ) -> None:
        """Abre o terminal de autenticacao do CLI escolhido."""
        params = GLib.Variant("(s)", (motor,))

        def apos(_valor: GLib.Variant | None, erro: str | None) -> None:
            if ao_terminar is not None:
                ao_terminar(erro)

        self._chamar("Entrar", params, None, 15_000, apos)

    def _ao_receber_sinal(
        self,
        _conn: Gio.DBusConnection,
        _sender: str,
        _path: str,
        _iface: str,
        _signal: str,
        params: GLib.Variant,
    ) -> None:
        if self._fechado:
            return
        try:
            sig_id, tipo, bruto = params.unpack()
        except (TypeError, ValueError):
            return
        sig_id = str(sig_id)
        tipo = str(tipo)
        bruto = str(bruto)

        if self._req_id is not None:
            if sig_id == self._req_id:
                self._despachar_evento(tipo, bruto)
        elif self._aguardando_id:
            self._buffer_pre_id.append((sig_id, tipo, bruto))

    def _despachar_evento(self, tipo: str, bruto: str) -> None:
        callback = self._ao_evento
        if callback is None:
            return
        try:
            dados = json.loads(bruto) if bruto else {}
            if not isinstance(dados, dict):
                dados = {}
        except ValueError:
            logger.warning("Payload JSON invalido no evento '%s'", tipo)
            dados = {}

        if tipo == "fim":
            self._limpar_pedido()
        callback(tipo, dados)
