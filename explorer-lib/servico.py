"""Atende os pedidos de outros programas (Área de Trabalho, Chrome...) que antes iam ao Thunar.

Telas (pasta, Lixeira, propriedades) abrem no Explorador; o resto é repassado ao Thunar.
"""
from gi.repository import Gio, GLib

import arquivos
import explorador

FM = "org.xfce.FileManager"
LIX = "org.xfce.Trash"
FD = "org.freedesktop.FileManager1"

_METODOS = {
    FM: {
        "CopyInto": "sassss", "CopyTo": "sasasss", "CreateFile": "ssss", "CreateFileFromTemplate": "ssss",
        "DisplayApplicationChooserDialog": "sbbss", "DisplayChooserDialog": "sbss",
        "DisplayFileProperties": "sss", "DisplayFolder": "sss", "DisplayFolderAndSelect": "ssss",
        "DisplayPreferencesDialog": "ss", "Execute": "ssasss", "Launch": "sss", "LaunchFiles": "sasss",
        "LinkInto": "sassss", "MoveInto": "sassss", "RenameFile": "sss", "UnlinkFiles": "sasss",
    },
    LIX: {"DisplayTrash": "ss", "EmptyTrash": "ss", "MoveToTrash": "asss", "QueryTrash": ("", "b")},
    FD: {"ShowFolders": "ass", "ShowItems": "ass", "ShowItemProperties": "ass"},
}


def _xml(iface: str) -> str:
    linhas = [f'<node><interface name="{iface}">']
    for nome, ass in _METODOS[iface].items():
        ent, sai = ass if isinstance(ass, tuple) else (ass, "")
        linhas.append(f'<method name="{nome}">')
        for direcao, tipos in (("in", ent), ("out", sai)):
            for t in GLib.VariantType.new(f"({tipos})").dup_string()[1:-1].replace("as", "A"):
                linhas.append(f'<arg type="{"as" if t == "A" else t}" direction="{direcao}"/>')
        linhas.append("</method>")
    if iface == LIX:
        linhas.append('<signal name="TrashChanged"/>')
    return "".join(linhas) + "</interface></node>"


def _uri(alvo: str) -> str:
    return alvo if "://" in alvo or alvo.startswith("trash:") else Gio.File.new_for_path(alvo).get_uri()


def _lixeira_cheia() -> bool:
    try:
        info = Gio.File.new_for_uri("trash:///").query_info("trash::item-count", Gio.FileQueryInfoFlags.NONE, None)
        return info.get_attribute_uint32("trash::item-count") > 0
    except GLib.Error:
        return False


def _propriedades(uri: str):
    gf = Gio.File.new_for_uri(uri)
    try:
        info = gf.query_info(arquivos.ATRIBUTOS_LISTAR, Gio.FileQueryInfoFlags.NONE, None)
    except GLib.Error:
        return
    explorador.JanelaPropriedades(None, [arquivos._item_de_info(gf, info)]).present()


def _esvaziar(sid: str):
    win = explorador.abrir_janela(["trash:///"], sid)
    win.apos_listar = win._esvaziar_lixeira  # pergunta antes; so com a lista completa


class Servico:
    def __init__(self, conexao: Gio.DBusConnection):
        self._con = conexao
        self.pendentes = 0
        for iface, caminho in ((FM, "/org/xfce/FileManager"), (LIX, "/org/xfce/FileManager"),
                               (FD, "/org/freedesktop/FileManager1")):
            info = Gio.DBusNodeInfo.new_for_xml(_xml(iface)).interfaces[0]
            conexao.register_object(caminho, info, self._chamada, None, None)
        # so depois de os objetos existirem; se outro ja for dono, entra na fila
        for nome in (FM, FD):
            Gio.bus_own_name_on_connection(conexao, nome, Gio.BusNameOwnerFlags.REPLACE, None, None)
        self._mon = None
        try:
            self._mon = Gio.File.new_for_uri("trash:///").monitor_directory(Gio.FileMonitorFlags.NONE, None)
            self._mon.connect("changed", self._lixeira_mudou)
        except GLib.Error:
            pass

    def _lixeira_mudou(self, *_a):
        try:
            self._con.emit_signal(None, "/org/xfce/FileManager", LIX, "TrashChanged", None)
        except GLib.Error:
            pass

    def _chamada(self, _con, _rem, caminho, iface, metodo, params, inv):
        p = params.unpack()
        if metodo == "QueryTrash":
            inv.return_value(GLib.Variant("(b)", (_lixeira_cheia(),)))
            return
        tela = {
            "DisplayFolder": lambda: explorador.abrir_janela([_uri(p[0])], p[2]),
            "DisplayFolderAndSelect": lambda: explorador.abrir_janela(
                ["--select", Gio.File.new_for_uri(_uri(p[0])).get_child(p[1]).get_uri()], p[3]),
            "DisplayTrash": lambda: explorador.abrir_janela(["trash:///"], p[1]),
            "EmptyTrash": lambda: _esvaziar(p[1]),
            "DisplayFileProperties": lambda: _propriedades(_uri(p[0])),
            "ShowFolders": lambda: [explorador.abrir_janela([_uri(u)], p[1]) for u in p[0][:5]],
            "ShowItems": lambda: [explorador.abrir_janela(["--select", _uri(u)], p[1]) for u in p[0][:5]],
            "ShowItemProperties": lambda: [_propriedades(_uri(u)) for u in p[0][:5]],
        }.get(metodo)
        if tela is not None:
            inv.return_value(None)
            self.pendentes += 1

            def abrir():
                self.pendentes -= 1
                tela()
                return False

            GLib.idle_add(abrir)
            return

        self.pendentes += 1

        def pronto(con, res):
            self.pendentes -= 1
            try:
                con.call_finish(res)
                inv.return_value(None)
            except GLib.Error as e:
                inv.return_gerror(e)

        self._con.call("org.xfce.Thunar", caminho, iface, metodo, params, None,
                       Gio.DBusCallFlags.NONE, 600000, None, pronto)
