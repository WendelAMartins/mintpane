#!/usr/bin/env python3
"""
Componentes e utilitários compartilhados para as telas internas de Configurações.
Segue o contrato definido em CONTRATO.md (GTK 3, Python 3.12, PyGObject).
"""
import ctypes
import gc
import os
import threading
import subprocess
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib, Pango


def run(cmd_lista, timeout=8, input_text=None):
    """Executa uma lista de argumentos (nunca shell) com LC_ALL=C."""
    if not isinstance(cmd_lista, (list, tuple)) or not cmd_lista:
        return 1, "", "Comando inválido"
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    try:
        r = subprocess.run(
            list(cmd_lista),
            input=input_text,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
            shell=False,
        )
        return r.returncode, r.stdout.strip(), r.stderr.strip()
    except subprocess.TimeoutExpired:
        return 1, "", "Tempo esgotado ao executar o comando."
    except FileNotFoundError:
        return 127, "", "Programa necessário não encontrado neste sistema."
    except Exception as e:
        return 1, "", str(e)


try:
    _libc = ctypes.CDLL("libc.so.6")
    _libc.mallopt(-3, 1 << 20)  # M_MMAP_THRESHOLD: imagens grandes voltam ao sistema ao serem liberadas
except (OSError, AttributeError):
    _libc = None
_devolver = {"id": None}


def devolver_memoria():
    """Pouco depois de trocar de tela, devolve ao sistema a memória da tela anterior."""
    def _fazer():
        _devolver["id"] = None
        gc.collect()
        if _libc is not None:
            _libc.malloc_trim(0)
        return False

    if _devolver["id"] is not None:
        GLib.source_remove(_devolver["id"])
    _devolver["id"] = GLib.timeout_add(1200, _fazer)


def run_bg(work, done=None):
    """Executa work() em thread secundária e chama done(resultado, erro) na thread do GTK."""
    def _runner():
        res = None
        err = None
        try:
            res = work()
        except Exception as e:
            err = e
        if done is not None:
            GLib.idle_add(_dispatch, done, res, err)

    def _dispatch(cb, res, err):
        cb(res, err)
        return False

    threading.Thread(target=_runner, daemon=True).start()


def xget(canal, prop, padrao=None):
    """Lê uma propriedade do xfconf-query; retorna padrao se não existir ou falhar."""
    rc, out, _err = run(["xfconf-query", "-c", str(canal), "-p", str(prop)])
    if rc != 0:
        return padrao
    return out


def xset(canal, prop, tipo, valor):
    """Grava uma propriedade do xfconf-query (criando com -n -t se necessário)."""
    if str(tipo) == "bool":
        if isinstance(valor, bool):
            val_str = "true" if valor else "false"
        else:
            val_str = "true" if str(valor).strip().lower() in ("true", "1", "yes", "on") else "false"
    else:
        val_str = str(valor)
    rc, _out, _err = run([
        "xfconf-query", "-c", str(canal),
        "-p", str(prop),
        "-n", "-t", str(tipo),
        "-s", val_str,
    ])
    return rc == 0


def alive(box):
    """Retorna False se a tela/widget já foi removida ou substituída."""
    if box is None:
        return False
    cur = box
    while cur is not None:
        if getattr(cur, "_win11_dead", False):
            return False
        if isinstance(cur, Gtk.Window):
            return True
        cur = cur.get_parent()
    return False


def _find_window(app_or_widget):
    if isinstance(app_or_widget, Gtk.Window):
        return app_or_widget
    if isinstance(app_or_widget, Gtk.Widget):
        top = app_or_widget.get_toplevel()
        if isinstance(top, Gtk.Window):
            return top
    return None


def confirm(app, titulo, texto, ok="Confirmar", danger=False):
    """Mostra diálogo de confirmação modal; retorna True se o usuário confirmar."""
    parent = _find_window(app)
    dlg = Gtk.MessageDialog(
        transient_for=parent,
        flags=Gtk.DialogFlags.MODAL,
        message_type=Gtk.MessageType.WARNING if danger else Gtk.MessageType.QUESTION,
        buttons=Gtk.ButtonsType.NONE,
        text=str(titulo),
    )
    if texto:
        dlg.format_secondary_text(str(texto))
    dlg.add_button("Cancelar", Gtk.ResponseType.CANCEL)
    ok_btn = dlg.add_button(str(ok), Gtk.ResponseType.YES)
    if danger:
        ok_btn.get_style_context().add_class("destructive-action")
        ok_btn.get_style_context().add_class("win11-btn-danger")
    dlg.set_default_response(Gtk.ResponseType.CANCEL)
    resp = dlg.run()
    dlg.destroy()
    return resp == Gtk.ResponseType.YES


def error(app, titulo, texto):
    """Mostra diálogo de erro amigável."""
    parent = _find_window(app)
    dlg = Gtk.MessageDialog(
        transient_for=parent,
        flags=Gtk.DialogFlags.MODAL,
        message_type=Gtk.MessageType.ERROR,
        buttons=Gtk.ButtonsType.OK,
        text=str(titulo),
    )
    if texto:
        dlg.format_secondary_text(str(texto))
    dlg.run()
    dlg.destroy()


def info(app, titulo, texto):
    """Mostra diálogo informativo."""
    parent = _find_window(app)
    dlg = Gtk.MessageDialog(
        transient_for=parent,
        flags=Gtk.DialogFlags.MODAL,
        message_type=Gtk.MessageType.INFO,
        buttons=Gtk.ButtonsType.OK,
        text=str(titulo),
    )
    if texto:
        dlg.format_secondary_text(str(texto))
    dlg.run()
    dlg.destroy()


def section(text):
    """Cria um rótulo de seção no padrão visual das Configurações."""
    lbl = Gtk.Label(label=str(text), xalign=0)
    lbl.get_style_context().add_class("section-title")
    lbl.set_margin_top(6)
    lbl.set_margin_bottom(2)
    return lbl


def loading(text="Carregando..."):
    """Cria um indicador visual simples de carregamento."""
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    box.set_margin_top(6)
    box.set_margin_bottom(6)
    spinner = Gtk.Spinner()
    spinner.start()
    lbl = Gtk.Label(label=str(text), xalign=0)
    lbl.get_style_context().add_class("loading-label")
    box.pack_start(spinner, False, False, 0)
    box.pack_start(lbl, False, False, 0)
    return box


def button(text, on_click, primary=False, danger=False):
    """Cria um botão no padrão visual das Configurações."""
    btn = Gtk.Button(label=str(text))
    ctx = btn.get_style_context()
    ctx.add_class("win11-btn")
    if primary:
        ctx.add_class("win11-btn-primary")
    if danger:
        ctx.add_class("win11-btn-danger")
    if on_click is not None:
        btn.connect("clicked", on_click)
    return btn


# Icones que o tema Win11 so tem em branco: a variante simbolica segue a cor do texto.
_ICONES_BRANCOS = {
    "audio-volume-high", "audio-volume-medium", "audio-volume-muted", "battery-good",
    "bluetooth-disabled", "display-brightness", "input-keyboard", "keyboard-layout",
    "microphone-sensitivity-high", "microphone-sensitivity-muted", "network-transmit-receive",
    "network-vpn", "network-wired", "network-wireless-hotspot", "notifications-disabled",
    "system-suspend",
}


def icon_visivel(name):
    return name + "-symbolic" if name in _ICONES_BRANCOS else name


def make_card(title, subtitle="", icon_name=None, right_widget=None, on_click=None):
    """Cria um cartão de configuração clicável ou informativo."""
    if on_click is not None:
        outer = Gtk.Button()
        outer.set_relief(Gtk.ReliefStyle.NONE)
    else:
        outer = Gtk.Frame()
        outer.set_shadow_type(Gtk.ShadowType.NONE)
    outer.get_style_context().add_class("settings-card")

    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    box.set_margin_start(14)
    box.set_margin_end(14)
    box.set_margin_top(10)
    box.set_margin_bottom(10)

    if icon_name:
        ic = Gtk.Image.new_from_icon_name(icon_visivel(icon_name), Gtk.IconSize.LARGE_TOOLBAR)
        ic.set_pixel_size(22)
        box.pack_start(ic, False, False, 0)

    tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    tl = Gtk.Label(label=str(title), xalign=0)
    tl.get_style_context().add_class("card-title")
    tl.set_ellipsize(Pango.EllipsizeMode.END)
    tbox.pack_start(tl, False, False, 0)
    sub_lbl = None
    if subtitle:
        sub_lbl = Gtk.Label(label=str(subtitle), xalign=0)
        sub_lbl.get_style_context().add_class("card-subtitle")
        sub_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        tbox.pack_start(sub_lbl, False, False, 0)
    box.pack_start(tbox, True, True, 0)

    if right_widget is not None:
        box.pack_end(right_widget, False, False, 0)
    elif on_click is not None:
        arr = Gtk.Label(label="›")
        arr.get_style_context().add_class("page-subtitle")
        box.pack_end(arr, False, False, 0)

    outer.add(box)
    outer._subtitle_label = sub_lbl
    if on_click is not None:
        outer.connect("clicked", on_click)
    return outer


def switch_row(title, subtitle, icon_name, active, on_change):
    """Cartão com interruptor. on_change(bool) roda em thread; False ou erro desfaz e avisa."""
    sw = Gtk.Switch()
    sw.set_active(bool(active))
    sw.set_valign(Gtk.Align.CENTER)
    card = make_card(title, subtitle, icon_name, right_widget=sw)

    guard = {"ignore": False}

    def _on_state_set(_widget, state):
        if guard["ignore"]:
            return False
        new_state = bool(state)
        prev_state = not new_state
        sw.set_sensitive(False)

        def _done(res, err):
            if not alive(card):
                return
            sw.set_sensitive(True)
            if err is not None or res is False:
                guard["ignore"] = True
                try:
                    sw.set_active(prev_state)
                    sw.set_state(prev_state)
                finally:
                    guard["ignore"] = False
                msg = str(err) if err is not None else "A alteração não pôde ser aplicada."
                error(card, "Não foi possível alterar a configuração", msg)

        run_bg(lambda: on_change(new_state), _done)
        return False

    sw.connect("state-set", _on_state_set)
    card._control = sw
    return card


def slider_row(title, subtitle, icon_name, value, lo, hi, step, on_change):
    """Cartão com controle deslizante. on_change(int) roda em thread com debounce de 200 ms."""
    scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, step)
    scale.set_value(value)
    scale.set_size_request(180, -1)
    scale.set_draw_value(True)
    card = make_card(title, subtitle, icon_name, right_widget=scale)

    timer = {"id": None}
    state = {"prev": value, "ignore": False, "busy": False, "pending": None}

    def _ao_vencer(val):
        timer["id"] = None
        return _apply(val)

    def _apply(val):
        if not alive(card):
            return False
        if state["busy"]:
            state["pending"] = val
            return False
        state["busy"] = True

        def _done(res, err):
            state["busy"] = False
            if not alive(card):
                state["pending"] = None
                return
            if err is not None or res is False:
                state["pending"] = None
                if timer["id"] is not None:
                    GLib.source_remove(timer["id"])
                    timer["id"] = None
                state["ignore"] = True
                try:
                    scale.set_value(state["prev"])
                finally:
                    state["ignore"] = False
                msg = str(err) if err is not None else "A alteração não pôde ser aplicada."
                error(card, "Não foi possível aplicar o valor", msg)
            else:
                state["prev"] = val
            if state["pending"] is not None:
                nxt = state["pending"]
                state["pending"] = None
                _apply(nxt)

        run_bg(lambda: on_change(int(round(val))), _done)
        return False

    def _on_changed(s):
        if state["ignore"]:
            return
        if timer["id"] is not None:
            GLib.source_remove(timer["id"])
        timer["id"] = GLib.timeout_add(200, _ao_vencer, s.get_value())

    def _on_destroy(_w):
        if timer["id"] is not None:
            GLib.source_remove(timer["id"])
            timer["id"] = None
        state["pending"] = None

    scale.connect("value-changed", _on_changed)
    card.connect("destroy", _on_destroy)
    card._control = scale
    return card


def combo_row(title, subtitle, icon_name, options, active_id, on_change):
    """Cartão com lista suspensa. options=[(id, texto)]. on_change(id) roda em thread."""
    combo = Gtk.ComboBoxText()
    combo.set_valign(Gtk.Align.CENTER)
    for opt_id, label in options:
        combo.append(str(opt_id), str(label))
    if active_id is not None:
        combo.set_active_id(str(active_id))
    card = make_card(title, subtitle, icon_name, right_widget=combo)

    state = {"prev": str(active_id) if active_id is not None else None, "ignore": False}

    def _on_changed(cb):
        if state["ignore"]:
            return
        new_id = cb.get_active_id()
        if new_id is None or new_id == state["prev"]:
            return
        prev_id = state["prev"]
        combo.set_sensitive(False)

        def _done(res, err):
            if not alive(card):
                return
            combo.set_sensitive(True)
            if err is not None or res is False:
                state["ignore"] = True
                try:
                    if prev_id is not None:
                        combo.set_active_id(prev_id)
                finally:
                    state["ignore"] = False
                msg = str(err) if err is not None else "A alteração não pôde ser aplicada."
                error(card, "Não foi possível alterar a opção", msg)
            else:
                state["prev"] = new_id

        run_bg(lambda: on_change(new_id), _done)

    combo.connect("changed", _on_changed)
    card._control = combo
    return card
