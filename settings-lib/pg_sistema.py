#!/usr/bin/env python3
"""
Subpáginas de Sistema para o app Configurações (estilo Windows 11, GTK 3).
Inclui: Tela, Som, Energia e bateria, Armazenamento, Notificações e Multitarefa.
"""
import json
import os
import re
import shutil
import glob

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib

import ui
import win11_backend as bk


# =============================================================================
# UTILITÁRIOS GERAIS
# =============================================================================

def _run_c(cmd, timeout=8, input_text=None):
    """Executa comando garantindo saída em LC_ALL=C, sem shell."""
    return ui.run(["env", "LC_ALL=C"] + list(cmd), timeout=timeout, input_text=input_text)


def _run_utf8(cmd, timeout=8, input_text=None):
    """Executa comando com LC_ALL=C.UTF-8 para preservar acentos na saída."""
    return ui.run(["env", "LC_ALL=C.UTF-8"] + list(cmd), timeout=timeout, input_text=input_text)


def _clear_box(box):
    for child in box.get_children():
        box.remove(child)


def _fmt_bytes(num):
    try:
        n = float(num)
    except (TypeError, ValueError):
        return "0 B"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024.0 or unit == "TB":
            if unit == "B":
                return f"{int(n)} B"
            return f"{n:.1f} {unit}".replace(".", ",")
        n /= 1024.0
    return f"{n:.1f} TB".replace(".", ",")


def _xget_int(channel, prop, default=0):
    val = ui.xget(channel, prop, None)
    if val is None or val == "":
        return default
    try:
        return int(str(val).strip())
    except (TypeError, ValueError):
        return default


def _xget_bool(channel, prop, default=False):
    val = ui.xget(channel, prop, None)
    if val is None or val == "":
        return default
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in ("true", "1", "yes", "sim")


def _xget_str_list(channel, prop):
    """Lê uma propriedade do tipo array de strings no xfconf-query."""
    rc, out, _ = _run_c(["xfconf-query", "-c", channel, "-p", prop])
    if rc != 0 or not out:
        return []
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    if not lines:
        return []
    # Cabeçalho padrão: "Value is an array with N items:"
    if lines[0].lower().startswith("value is an array"):
        return lines[1:]
    return lines


def _xset_str_list(channel, prop, items):
    """Grava uma lista de strings no xfconf-query."""
    if not items:
        rc, _, _ = _run_c(["xfconf-query", "-c", channel, "-p", prop, "-r"])
        return rc == 0
    cmd = ["xfconf-query", "-c", channel, "-p", prop, "-n", "-a"]
    for item in items:
        cmd.extend(["-t", "string", "-s", str(item)])
    rc, _, _ = _run_c(cmd)
    return rc == 0


def _make_value_label(text):
    lbl = Gtk.Label(label=text, xalign=1)
    lbl.get_style_context().add_class("card-subtitle")
    return lbl


def _make_progress_bar(fraction, text=None):
    bar = Gtk.ProgressBar()
    bar.set_fraction(max(0.0, min(1.0, float(fraction))))
    if text:
        bar.set_show_text(True)
        bar.set_text(text)
    bar.set_valign(Gtk.Align.CENTER)
    return bar


# =============================================================================
# 1. TELA (com reversão automática em 15 s sobrevivendo à troca de tela)
# =============================================================================

_VIDEO_REVERT = {
    "timer_id": None,
    "remaining": 0,
    "snapshot": None,
    "dialog": None,
    "label": None,
    "app": None,
    "active_box": None,
    "hooked_app": None,
}

_ORIENTATION_OPTIONS = [
    ("normal", "Paisagem"),
    ("inverted", "Paisagem (virada)"),
    ("left", "Retrato (esquerda)"),
    ("right", "Retrato (direita)"),
]

_DPI_OPTIONS = [
    ("96", "100% (padrão)"),
    ("108", "112% (um pouco maior)"),
    ("120", "125% (maior)"),
    ("144", "150% (muito maior)"),
]

_SCREEN_OFF_OPTIONS = [
    ("1", "1 minuto"),
    ("2", "2 minutos"),
    ("5", "5 minutos"),
    ("10", "10 minutos"),
    ("15", "15 minutos"),
    ("30", "30 minutos"),
    ("60", "1 hora"),
    ("0", "Nunca"),
]


def _parse_xrandr_full():
    """Retorna lista de saídas conectadas com modo, posição, rotação e se está ativa."""
    rc, out, _ = _run_c(["xrandr", "--query"])
    if rc != 0:
        return []
    displays = []
    cur = None
    for line in out.splitlines():
        m_conn = re.match(r"^(\S+)\s+connected\b(.*)$", line)
        if m_conn:
            name = m_conn.group(1)
            rest = m_conn.group(2)
            primary = "primary" in rest.split()
            m_geom = re.search(r"(\d+x\d+)\+(\d+)\+(\d+)", rest)
            active = m_geom is not None
            pos_x = int(m_geom.group(2)) if m_geom else 0
            pos_y = int(m_geom.group(3)) if m_geom else 0
            # rotação aparece antes de "("
            before_paren = rest.split("(", 1)[0]
            rotation = "normal"
            for token in before_paren.split():
                if token in ("normal", "left", "right", "inverted"):
                    rotation = token
                    break
            up = name.upper()
            if up.startswith(("EDP", "LVDS")):
                friendly = "Tela do notebook"
            elif up.startswith(("HDMI", "DP", "DISPLAYPORT")):
                friendly = "Monitor externo (HDMI)"
            else:
                friendly = f"Tela {len(displays) + 1}"
            cur = {
                "name": name,
                "label": friendly,
                "primary": primary,
                "active": active,
                "current": "",
                "refresh": None,
                "pos": f"{pos_x}x{pos_y}",
                "pos_x": pos_x,
                "pos_y": pos_y,
                "rotation": rotation,
                "modes": [],
                "preferred": "",
            }
            displays.append(cur)
        elif cur is not None and line.startswith("   "):
            m_mode = re.match(r"^\s+(\d+x\d+)\s+(.*)$", line)
            if m_mode:
                mode = m_mode.group(1)
                flags = m_mode.group(2)
                if mode not in cur["modes"]:
                    cur["modes"].append(mode)
                if "*" in flags:
                    cur["current"] = mode
                    m_rr = re.search(r"(\d+(?:\.\d+)?)\*", flags)
                    if m_rr:
                        cur["refresh"] = float(m_rr.group(1))
                if "+" in flags and not cur["preferred"]:
                    cur["preferred"] = mode
    return displays


def _build_restore_cmd(snapshot):
    cmd = ["xrandr"]
    for d in snapshot:
        cmd.extend(["--output", d["name"]])
        if d["active"]:
            if d["current"]:
                cmd.extend(["--mode", d["current"]])
            else:
                cmd.append("--auto")
            cmd.extend(["--pos", d["pos"], "--rotate", d["rotation"]])
            if d["primary"]:
                cmd.append("--primary")
        else:
            cmd.append("--off")
    return cmd


def _build_auto_restore_cmd(snapshot):
    cmd = ["xrandr"]
    for d in snapshot:
        cmd.extend(["--output", d["name"]])
        if d["active"]:
            cmd.extend(["--auto", "--pos", d["pos"], "--rotate", d["rotation"]])
            if d["primary"]:
                cmd.append("--primary")
        else:
            cmd.append("--off")
    return cmd


def _detect_multi_mode(displays):
    if len(displays) < 2:
        return "single"
    d1, d2 = displays[0], displays[1]
    if d1["active"] and not d2["active"]:
        return "only1"
    if d2["active"] and not d1["active"]:
        return "only2"
    if d1["active"] and d2["active"]:
        if d1["pos_x"] == d2["pos_x"] and d1["pos_y"] == d2["pos_y"]:
            return "mirror"
        return "extend"
    return "only1"


def _cancel_revert_timer(close_dialog=True):
    tid = _VIDEO_REVERT["timer_id"]
    if tid is not None:
        try:
            GLib.source_remove(tid)
        except Exception:
            pass
        _VIDEO_REVERT["timer_id"] = None
    _VIDEO_REVERT["remaining"] = 0
    _VIDEO_REVERT["snapshot"] = None
    if close_dialog and _VIDEO_REVERT["dialog"] is not None:
        dlg = _VIDEO_REVERT["dialog"]
        _VIDEO_REVERT["dialog"] = None
        _VIDEO_REVERT["label"] = None
        try:
            dlg.destroy()
        except Exception:
            pass


def _revert_video_sync():
    snapshot = _VIDEO_REVERT["snapshot"]
    _cancel_revert_timer(close_dialog=True)
    if not snapshot:
        return
    cmd = _build_restore_cmd(snapshot)
    rc, _, _ = _run_c(cmd, timeout=10)
    if rc != 0:
        _run_c(_build_auto_restore_cmd(snapshot), timeout=10)


def _ensure_close_hook(app):
    if app is None or _VIDEO_REVERT.get("hooked_app") is app:
        return
    _VIDEO_REVERT["hooked_app"] = app

    def _on_app_close(*_args):
        if _VIDEO_REVERT["snapshot"]:
            _revert_video_sync()
        return False

    try:
        app.connect("delete-event", _on_app_close)
        app.connect("destroy", _on_app_close)
    except Exception:
        pass


def _revert_video_now():
    snapshot = _VIDEO_REVERT["snapshot"]
    app = _VIDEO_REVERT["app"]
    box = _VIDEO_REVERT["active_box"]
    _cancel_revert_timer(close_dialog=True)
    if not snapshot:
        return

    cmd = _build_restore_cmd(snapshot)

    def _work():
        rc, out, err = _run_c(cmd, timeout=10)
        if rc != 0:
            auto_cmd = _build_auto_restore_cmd(snapshot)
            rc2, out2, err2 = _run_c(auto_cmd, timeout=10)
            return True, rc2, (err2 or out2 or err or out)
        return False, rc, ""

    def _done(res, err):
        if app is not None:
            failed_first = False
            rc_auto = 0
            msg = ""
            if err:
                failed_first = True
                rc_auto = 1
                msg = str(err)
            elif res is not None:
                failed_first, rc_auto, msg = res
            if failed_first:
                if rc_auto == 0:
                    ui.error(
                        app,
                        "Tela restaurada no modo automático",
                        "Não foi possível voltar exatamente ao modo anterior, então o ajuste automático foi aplicado.",
                    )
                else:
                    ui.error(
                        app,
                        "Falha ao restaurar a tela",
                        msg or "Não foi possível restaurar a configuração anterior da tela.",
                    )
        # Só atualiza a tela se ela ainda estiver aberta; não interfere se o usuário trocou de página.
        if app is not None and box is not None and ui.alive(box):
            app.reload_page()

    ui.run_bg(_work, _done)


def _on_revert_tick():
    _VIDEO_REVERT["remaining"] -= 1
    rem = _VIDEO_REVERT["remaining"]
    lbl = _VIDEO_REVERT["label"]
    if lbl is not None:
        try:
            lbl.set_text(
                f"As alterações anteriores serão restauradas automaticamente em {max(0, rem)} s."
            )
        except Exception:
            pass
    if rem <= 0:
        _VIDEO_REVERT["timer_id"] = None
        _revert_video_now()
        return False
    return True


def _apply_video_change_with_revert(app, box, snapshot, cmd):
    """Aplica mudança de vídeo e inicia contagem regressiva de 15 s (sobrevive à troca de tela)."""
    if not snapshot:
        ui.error(app, "Erro na tela", "Não foi possível ler a configuração atual do monitor.")
        return

    def _work():
        rc, out, err = _run_c(cmd, timeout=10)
        return rc, out, err

    def _done(res, err):
        if err or res is None or res[0] != 0:
            msg = str(err) if err else (res[2] or res[1] or "Não foi possível aplicar a configuração de tela.")
            if ui.alive(box):
                ui.error(app, "Falha ao alterar a tela", msg)
            return

        # Se já havia uma reversão pendente, mantém o snapshot original mais antigo.
        prev_snapshot = _VIDEO_REVERT["snapshot"] or snapshot
        _cancel_revert_timer(close_dialog=True)
        _VIDEO_REVERT["snapshot"] = prev_snapshot
        _VIDEO_REVERT["remaining"] = 15
        _VIDEO_REVERT["app"] = app
        _VIDEO_REVERT["active_box"] = box

        dlg = Gtk.Dialog(
            title="Manter estas configurações de vídeo?",
            transient_for=app,
            flags=Gtk.DialogFlags.MODAL,
        )
        dlg.set_default_size(400, 140)
        dlg.set_resizable(False)
        dlg.add_button("Reverter agora", Gtk.ResponseType.CANCEL)
        ok_btn = dlg.add_button("Manter alterações", Gtk.ResponseType.OK)
        ok_btn.get_style_context().add_class("suggested-action")

        area = dlg.get_content_area()
        area.set_spacing(10)
        area.set_margin_start(18)
        area.set_margin_end(18)
        area.set_margin_top(14)
        area.set_margin_bottom(8)

        title_lbl = Gtk.Label(
            label="Você consegue ver a tela normalmente com este ajuste?",
            xalign=0,
        )
        title_lbl.set_line_wrap(True)
        title_lbl.get_style_context().add_class("card-title")
        area.pack_start(title_lbl, False, False, 0)

        cd_lbl = Gtk.Label(
            label="As alterações anteriores serão restauradas automaticamente em 15 s.",
            xalign=0,
        )
        cd_lbl.set_line_wrap(True)
        cd_lbl.get_style_context().add_class("card-subtitle")
        area.pack_start(cd_lbl, False, False, 0)

        def _on_response(_d, resp):
            if resp == Gtk.ResponseType.OK:
                _cancel_revert_timer(close_dialog=True)

                def _save_displays():
                    rot_map = {"normal": 0, "left": 90, "inverted": 180, "right": 270}
                    for d in _parse_xrandr_full():
                        base = f"/Default/{d['name']}"
                        ui.xset("displays", f"{base}/Active", "bool", bool(d["active"]))
                        ui.xset("displays", f"{base}/Primary", "bool", bool(d["primary"]))
                        ui.xset("displays", f"{base}/Rotation", "int", int(rot_map.get(d["rotation"], 0)))
                        ui.xset("displays", f"{base}/Position/X", "int", int(d["pos_x"]))
                        ui.xset("displays", f"{base}/Position/Y", "int", int(d["pos_y"]))
                        if d["active"] and d["current"]:
                            ui.xset("displays", f"{base}/Resolution", "string", str(d["current"]))
                        if d["active"] and d.get("refresh") is not None:
                            ui.xset("displays", f"{base}/RefreshRate", "double", float(d["refresh"]))

                ui.run_bg(
                    _save_displays,
                    lambda _r, _e: app.reload_page() if ui.alive(box) else None,
                )
            else:
                _revert_video_now()

        dlg.connect("response", _on_response)
        _VIDEO_REVERT["dialog"] = dlg
        _VIDEO_REVERT["label"] = cd_lbl
        _ensure_close_hook(app)
        _VIDEO_REVERT["timer_id"] = GLib.timeout_add_seconds(1, _on_revert_tick)
        dlg.show_all()

    ui.run_bg(_work, _done)


def build_tela(app, box):
    _VIDEO_REVERT["app"] = app
    _VIDEO_REVERT["active_box"] = box

    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    holder.pack_start(ui.loading(), False, False, 0)
    box.pack_start(holder, False, False, 0)

    def _work():
        displays = _parse_xrandr_full()
        bl = bk.get_brightness()
        dpi = _xget_int("xsettings", "/Xft/DPI", 96)
        # Normaliza DPI para uma das opções conhecidas
        dpi_str = str(dpi)
        if dpi_str not in ("96", "108", "120", "144"):
            dpi_str = "96"
        screen_off_ac = _xget_int("xfce4-power-manager", "/xfce4-power-manager/dpms-on-ac-off", 10)
        screen_off_bat = _xget_int("xfce4-power-manager", "/xfce4-power-manager/dpms-on-battery-off", 5)
        return {
            "displays": displays,
            "brightness": bl,
            "dpi": dpi_str,
            "screen_off_ac": screen_off_ac,
            "screen_off_bat": screen_off_bat,
        }

    def _done(data, err):
        if not ui.alive(box):
            return
        _clear_box(holder)
        if err or not data:
            holder.pack_start(
                ui.make_card("Não foi possível carregar as opções de tela", str(err or ""), "dialog-warning"),
                False, False, 0,
            )
            holder.show_all()
            return

        displays = data["displays"]
        bl = data["brightness"]

        # Brilho e cor
        holder.pack_start(ui.section("Brilho e cor"), False, False, 0)
        if bl is not None:
            pct, _cur, _mx = bl

            def _set_bl(val):
                rc, _, err_msg = bk.set_brightness(int(val))
                if rc != 0:
                    raise RuntimeError(err_msg or "Não foi possível ajustar o brilho da tela.")
                return True

            holder.pack_start(
                ui.slider_row(
                    "Brilho",
                    "Ajuste a luminosidade da tela integrada",
                    "display-brightness",
                    max(5, min(100, int(pct))),
                    5, 100, 5,
                    _set_bl,
                ),
                False, False, 0,
            )
        else:
            holder.pack_start(
                ui.make_card(
                    "Brilho",
                    "Controle de brilho não disponível neste monitor",
                    "display-brightness",
                ),
                False, False, 0,
            )

        # Escala e layout
        holder.pack_start(ui.section("Escala e layout"), False, False, 0)

        def _set_dpi(val):
            if not ui.xset("xsettings", "/Xft/DPI", "int", int(val)):
                raise RuntimeError("Não foi possível alterar o tamanho do texto.")
            return True

        holder.pack_start(
            ui.combo_row(
                "Tamanho do texto",
                "Ajuste o tamanho dos textos e ícones na tela",
                "preferences-desktop-font",
                _DPI_OPTIONS,
                data["dpi"],
                _set_dpi,
            ),
            False, False, 0,
        )

        # Várias telas (quando há 2 ou mais monitores conectados)
        if len(displays) >= 2:
            d1, d2 = displays[0], displays[1]
            multi_opts = [
                ("mirror", "Duplicar estas telas"),
                ("extend", "Estender estas telas"),
                ("only1", f"Mostrar somente em {d1['label']}"),
                ("only2", f"Mostrar somente em {d2['label']}"),
            ]
            current_multi = _detect_multi_mode(displays)
            multi_combo = Gtk.ComboBoxText()
            for opt_id, opt_txt in multi_opts:
                multi_combo.append(opt_id, opt_txt)
            multi_combo.set_active_id(current_multi)
            multi_combo.set_valign(Gtk.Align.CENTER)

            def _apply_multi(_b):
                choice = multi_combo.get_active_id()
                if not choice:
                    return
                m1 = d1["current"] or d1["preferred"] or (d1["modes"][0] if d1["modes"] else "")
                m2 = d2["current"] or d2["preferred"] or (d2["modes"][0] if d2["modes"] else "")
                if choice == "mirror":
                    cmd = ["xrandr", "--output", d1["name"], "--auto", "--primary", "--output", d2["name"], "--auto", "--same-as", d1["name"]]
                elif choice == "extend":
                    cmd = ["xrandr", "--output", d1["name"], "--auto", "--primary", "--output", d2["name"], "--auto", "--right-of", d1["name"]]
                elif choice == "only1":
                    cmd = ["xrandr", "--output", d1["name"]]
                    if m1:
                        cmd.extend(["--mode", m1])
                    else:
                        cmd.append("--auto")
                    cmd.extend(["--primary", "--output", d2["name"], "--off"])
                else:
                    cmd = ["xrandr", "--output", d2["name"]]
                    if m2:
                        cmd.extend(["--mode", m2])
                    else:
                        cmd.append("--auto")
                    cmd.extend(["--primary", "--output", d1["name"], "--off"])
                _apply_video_change_with_revert(app, box, displays, cmd)

            mctrl = Gtk.Box(spacing=6)
            mctrl.pack_start(multi_combo, False, False, 0)
            mctrl.pack_start(ui.button("Aplicar", _apply_multi, primary=True), False, False, 0)
            holder.pack_start(
                ui.make_card(
                    "Várias telas",
                    "Escolha como usar os monitores conectados",
                    "video-display",
                    right_widget=mctrl,
                ),
                False, False, 0,
            )

        # Resolução e orientação por monitor conectado
        for idx, d in enumerate(displays, start=1):
            label_title = d["label"] if len(displays) > 1 else f"Resolução e orientação ({d['label']})"
            sub = "Monitor principal" if d["primary"] else ("Ativo" if d["active"] else "Desativado")
            if d["current"]:
                sub = f"{sub} • Atual: {d['current']}"

            if d["modes"]:
                res_cb = Gtk.ComboBoxText()
                for m in d["modes"][:18]:
                    res_cb.append(m, m)
                res_cb.set_active_id(d["current"] or d["preferred"] or d["modes"][0])
                res_cb.set_valign(Gtk.Align.CENTER)

                rot_cb = Gtk.ComboBoxText()
                for rid, rtxt in _ORIENTATION_OPTIONS:
                    rot_cb.append(rid, rtxt)
                rot_cb.set_active_id(d["rotation"] if d["rotation"] in ("normal", "inverted", "left", "right") else "normal")
                rot_cb.set_valign(Gtk.Align.CENTER)

                def _apply_disp(_b, out_name=d["name"], rcb=res_cb, ocb=rot_cb, snap=displays):
                    mode = rcb.get_active_id()
                    rot = ocb.get_active_id() or "normal"
                    if not mode:
                        return
                    cmd = ["xrandr", "--output", out_name, "--mode", mode, "--rotate", rot]
                    _apply_video_change_with_revert(app, box, snap, cmd)

                dctrl = Gtk.Box(spacing=6)
                dctrl.pack_start(res_cb, False, False, 0)
                dctrl.pack_start(rot_cb, False, False, 0)
                dctrl.pack_start(ui.button("Aplicar", _apply_disp, primary=True), False, False, 0)
                holder.pack_start(
                    ui.make_card(label_title, sub, "video-display", right_widget=dctrl),
                    False, False, 0,
                )

        # Economia de energia da tela
        holder.pack_start(ui.section("Economia de energia"), False, False, 0)

        def _nearest_opt(val, opts):
            s = str(val)
            if any(k == s for k, _ in opts):
                return s
            return "10"

        def _set_screen_off_ac(val):
            minutes = int(val)
            ui.xset("xfce4-power-manager", "/xfce4-power-manager/dpms-on-ac-sleep", "uint", minutes)
            ok2 = ui.xset("xfce4-power-manager", "/xfce4-power-manager/dpms-on-ac-off", "uint", minutes)
            ui.xset("xfce4-power-manager", "/xfce4-power-manager/blank-on-ac", "int", minutes)
            other = _xget_int("xfce4-power-manager", "/xfce4-power-manager/dpms-on-battery-off", 5)
            enabled = (minutes > 0) or (other > 0)
            ok1 = ui.xset("xfce4-power-manager", "/xfce4-power-manager/dpms-enabled", "bool", enabled)
            if not (ok1 and ok2):
                raise RuntimeError("Não foi possível alterar o tempo para desligar a tela na tomada.")
            return True

        def _set_screen_off_bat(val):
            minutes = int(val)
            ui.xset("xfce4-power-manager", "/xfce4-power-manager/dpms-on-battery-sleep", "uint", minutes)
            ok2 = ui.xset("xfce4-power-manager", "/xfce4-power-manager/dpms-on-battery-off", "uint", minutes)
            ui.xset("xfce4-power-manager", "/xfce4-power-manager/blank-on-battery", "int", minutes)
            other = _xget_int("xfce4-power-manager", "/xfce4-power-manager/dpms-on-ac-off", 10)
            enabled = (minutes > 0) or (other > 0)
            ok1 = ui.xset("xfce4-power-manager", "/xfce4-power-manager/dpms-enabled", "bool", enabled)
            if not (ok1 and ok2):
                raise RuntimeError("Não foi possível alterar o tempo para desligar a tela na bateria.")
            return True

        holder.pack_start(
            ui.combo_row(
                "Desligar a tela na tomada",
                "Tempo ocioso antes de apagar a tela com carregador",
                "preferences-system-power",
                _SCREEN_OFF_OPTIONS,
                _nearest_opt(data["screen_off_ac"], _SCREEN_OFF_OPTIONS),
                _set_screen_off_ac,
            ),
            False, False, 0,
        )
        holder.pack_start(
            ui.combo_row(
                "Desligar a tela na bateria",
                "Tempo ocioso antes de apagar a tela fora da tomada",
                "battery",
                _SCREEN_OFF_OPTIONS,
                _nearest_opt(data["screen_off_bat"], _SCREEN_OFF_OPTIONS),
                _set_screen_off_bat,
            ),
            False, False, 0,
        )

        holder.show_all()

    ui.run_bg(_work, _done)


# =============================================================================
# 2. SOM
# =============================================================================

def _is_null_str(val):
    return not val or str(val).strip() in ("", "(null)")


def _pactl_text_descriptions(kind):
    """Obtém descrições pela saída em texto (LC_ALL=C.UTF-8) para contornar '(null)' no JSON."""
    rc, out, _ = _run_utf8(["pactl", "list", kind], timeout=6)
    if rc != 0 or not out:
        return {}
    descs = {}
    cur_name = None
    cur_desc = None
    cur_dev_desc = None

    def _flush():
        if cur_name:
            best = cur_desc if not _is_null_str(cur_desc) else cur_dev_desc
            if not _is_null_str(best):
                descs[cur_name] = best

    for line in out.splitlines():
        if re.match(r"^(Sink|Source|Sink Input|Source Output)\s+#\d+", line):
            _flush()
            cur_name = None
            cur_desc = None
            cur_dev_desc = None
            continue
        s = line.strip()
        if s.startswith("Name:"):
            cur_name = s.split(":", 1)[1].strip()
        elif s.startswith("Description:"):
            cur_desc = s.split(":", 1)[1].strip()
        elif s.startswith("device.description ="):
            val = s.split("=", 1)[1].strip().strip('"')
            if not _is_null_str(val):
                cur_dev_desc = val
    _flush()
    return descs


def _pactl_json(kind):
    rc, out, _ = _run_utf8(["pactl", "-f", "json", "list", kind], timeout=6)
    if rc != 0 or not out:
        return []
    try:
        data = json.loads(out)
        if not isinstance(data, list):
            return []
    except Exception:
        return []

    if kind in ("sinks", "sources"):
        needs_text = any(
            _is_null_str(item.get("description"))
            or _is_null_str((item.get("properties") or {}).get("device.description"))
            for item in data
            if isinstance(item, dict)
        )
        if needs_text:
            descs = _pactl_text_descriptions(kind)
            for item in data:
                if not isinstance(item, dict):
                    continue
                name = item.get("name", "")
                if _is_null_str(item.get("description")) and name in descs:
                    item["description"] = descs[name]
                props = item.get("properties")
                if isinstance(props, dict) and _is_null_str(props.get("device.description")) and name in descs:
                    props["device.description"] = descs[name]
    return data


def _pactl_volume_pct(obj):
    vol_map = obj.get("volume") or {}
    if isinstance(vol_map, dict):
        for ch_info in vol_map.values():
            if isinstance(ch_info, dict) and "value_percent" in ch_info:
                m = re.search(r"(\d+)%", str(ch_info["value_percent"]))
                if m:
                    return max(0, min(150, int(m.group(1))))
    return 50


def _test_sound_cmd():
    if shutil.which("canberra-gtk-play"):
        return ["canberra-gtk-play", "-i", "bell"]
    if shutil.which("paplay"):
        for path in (
            "/usr/share/sounds/freedesktop/stereo/complete.oga",
            "/usr/share/sounds/freedesktop/stereo/bell.oga",
            "/usr/share/sounds/freedesktop/stereo/audio-volume-change.oga",
        ):
            if os.path.isfile(path):
                return ["paplay", path]
    return None


def _sink_display_name(s):
    desc = s.get("description")
    if not _is_null_str(desc):
        return desc
    dev_desc = (s.get("properties") or {}).get("device.description")
    if not _is_null_str(dev_desc):
        return dev_desc
    return s.get("name", "Dispositivo")


def build_som(app, box):
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    holder.pack_start(ui.loading(), False, False, 0)
    box.pack_start(holder, False, False, 0)

    def _work():
        sinks = _pactl_json("sinks")
        sources_all = _pactl_json("sources")
        sources = [s for s in sources_all if not str(s.get("name", "")).endswith(".monitor")]
        inputs = _pactl_json("sink-inputs")
        _, def_sink, _ = _run_c(["pactl", "get-default-sink"])
        _, def_source, _ = _run_c(["pactl", "get-default-source"])
        return {
            "sinks": sinks,
            "sources": sources,
            "inputs": inputs,
            "def_sink": def_sink.strip(),
            "def_source": def_source.strip(),
            "has_test": _test_sound_cmd() is not None,
        }

    def _done(data, err):
        if not ui.alive(box):
            return
        _clear_box(holder)
        if err or not data:
            holder.pack_start(
                ui.make_card("Não foi possível carregar o áudio", str(err or ""), "dialog-warning"),
                False, False, 0,
            )
            holder.show_all()
            return

        sinks = data["sinks"]
        sources = data["sources"]
        inputs = data["inputs"]
        def_sink = data["def_sink"]
        def_source = data["def_source"]

        # SAÍDA
        holder.pack_start(ui.section("Saída"), False, False, 0)
        if sinks:
            sink_opts = [(s["name"], _sink_display_name(s)) for s in sinks]
            active_sink = def_sink if any(s["name"] == def_sink for s in sinks) else sinks[0]["name"]

            def _set_default_sink(name):
                rc, _, err_msg = _run_c(["pactl", "set-default-sink", name])
                if rc != 0:
                    raise RuntimeError(err_msg or "Não foi possível alterar o dispositivo de saída.")
                GLib.idle_add(lambda: app.reload_page() if ui.alive(box) else None)
                return True

            holder.pack_start(
                ui.combo_row(
                    "Dispositivo de saída",
                    "Escolha onde reproduzir o som",
                    "audio-speakers",
                    sink_opts,
                    active_sink,
                    _set_default_sink,
                ),
                False, False, 0,
            )

            cur_sink = next((s for s in sinks if s["name"] == active_sink), sinks[0])
            s_vol = min(100, _pactl_volume_pct(cur_sink))
            s_muted = bool(cur_sink.get("mute", False))

            def _set_sink_vol(val, name=cur_sink["name"]):
                rc, _, err_msg = _run_c(["pactl", "set-sink-volume", name, f"{int(val)}%"])
                if rc != 0:
                    raise RuntimeError(err_msg or "Não foi possível ajustar o volume de saída.")
                return True

            def _set_sink_unmuted(active, name=cur_sink["name"]):
                rc, _, err_msg = _run_c(["pactl", "set-sink-mute", name, "0" if active else "1"])
                if rc != 0:
                    raise RuntimeError(err_msg or "Não foi possível alterar o som de saída.")
                return True

            holder.pack_start(
                ui.slider_row(
                    "Volume de saída",
                    _sink_display_name(cur_sink),
                    "audio-volume-high",
                    s_vol, 0, 100, 2,
                    _set_sink_vol,
                ),
                False, False, 0,
            )
            holder.pack_start(
                ui.switch_row(
                    "Som de saída ativado",
                    "Desligue para silenciar os alto-falantes ou fones",
                    "audio-volume-muted" if s_muted else "audio-volume-medium",
                    not s_muted,
                    _set_sink_unmuted,
                ),
                False, False, 0,
            )

            if data["has_test"]:
                def _play_test(_b):
                    cmd = _test_sound_cmd()
                    if not cmd:
                        return
                    ui.run_bg(
                        lambda: _run_c(cmd, timeout=5),
                        lambda res, e: (
                            ui.error(app, "Não foi possível testar o som", str(e or (res[2] if res else "")))
                            if ui.alive(box) and (e or not res or res[0] != 0)
                            else None
                        ),
                    )

                holder.pack_start(
                    ui.make_card(
                        "Testar som",
                        "Reproduz um alerta curto no dispositivo de saída atual",
                        "multimedia-volume-control",
                        right_widget=ui.button("Testar", _play_test),
                    ),
                    False, False, 0,
                )
        else:
            holder.pack_start(
                ui.make_card("Nenhum dispositivo de saída encontrado", "Verifique se há fones ou caixas conectados", "audio-speakers"),
                False, False, 0,
            )

        # ENTRADA
        holder.pack_start(ui.section("Entrada"), False, False, 0)
        if sources:
            src_opts = [(s["name"], _sink_display_name(s)) for s in sources]
            active_src = def_source if any(s["name"] == def_source for s in sources) else sources[0]["name"]

            def _set_default_src(name):
                rc, _, err_msg = _run_c(["pactl", "set-default-source", name])
                if rc != 0:
                    raise RuntimeError(err_msg or "Não foi possível alterar o dispositivo de entrada.")
                GLib.idle_add(lambda: app.reload_page() if ui.alive(box) else None)
                return True

            holder.pack_start(
                ui.combo_row(
                    "Dispositivo de entrada",
                    "Escolha qual microfone usar",
                    "audio-input-microphone",
                    src_opts,
                    active_src,
                    _set_default_src,
                ),
                False, False, 0,
            )

            cur_src = next((s for s in sources if s["name"] == active_src), sources[0])
            m_vol = min(100, _pactl_volume_pct(cur_src))
            m_muted = bool(cur_src.get("mute", False))

            def _set_src_vol(val, name=cur_src["name"]):
                rc, _, err_msg = _run_c(["pactl", "set-source-volume", name, f"{int(val)}%"])
                if rc != 0:
                    raise RuntimeError(err_msg or "Não foi possível ajustar o volume do microfone.")
                return True

            def _set_src_unmuted(active, name=cur_src["name"]):
                rc, _, err_msg = _run_c(["pactl", "set-source-mute", name, "0" if active else "1"])
                if rc != 0:
                    raise RuntimeError(err_msg or "Não foi possível alterar o estado do microfone.")
                return True

            holder.pack_start(
                ui.slider_row(
                    "Volume do microfone",
                    _sink_display_name(cur_src),
                    "audio-input-microphone",
                    m_vol, 0, 100, 2,
                    _set_src_vol,
                ),
                False, False, 0,
            )
            holder.pack_start(
                ui.switch_row(
                    "Microfone ativado",
                    "Desligue para silenciar a entrada de áudio",
                    "microphone-sensitivity-muted" if m_muted else "microphone-sensitivity-high",
                    not m_muted,
                    _set_src_unmuted,
                ),
                False, False, 0,
            )
        else:
            holder.pack_start(
                ui.make_card("Nenhum microfone encontrado", "Conecte um microfone para ajustar a entrada", "audio-input-microphone"),
                False, False, 0,
            )

        # MIXER DE VOLUME (por aplicativo)
        holder.pack_start(ui.section("Mixer de volume"), False, False, 0)
        if inputs:
            for inp in inputs:
                idx = inp.get("index")
                props = inp.get("properties") or {}
                raw_app = props.get("application.name")
                raw_media = props.get("media.name")
                app_name = (
                    (raw_app if not _is_null_str(raw_app) else None)
                    or (raw_media if not _is_null_str(raw_media) else None)
                    or f"Aplicativo {idx}"
                )
                media_title = raw_media if not _is_null_str(raw_media) else ""
                sub = media_title if media_title and media_title != app_name else "Em reprodução"
                vol = min(100, _pactl_volume_pct(inp))
                muted = bool(inp.get("mute", False))

                def _set_app_vol(val, sid=str(idx)):
                    rc, _, err_msg = _run_c(["pactl", "set-sink-input-volume", sid, f"{int(val)}%"])
                    if rc != 0:
                        raise RuntimeError(err_msg or "Não foi possível ajustar o volume do aplicativo.")
                    return True

                def _set_app_unmuted(active, sid=str(idx)):
                    rc, _, err_msg = _run_c(["pactl", "set-sink-input-mute", sid, "0" if active else "1"])
                    if rc != 0:
                        raise RuntimeError(err_msg or "Não foi possível alterar o áudio do aplicativo.")
                    return True

                holder.pack_start(
                    ui.slider_row(
                        app_name,
                        sub,
                        "applications-multimedia",
                        vol, 0, 100, 2,
                        _set_app_vol,
                    ),
                    False, False, 0,
                )
                holder.pack_start(
                    ui.switch_row(
                        f"Áudio de {app_name}",
                        "Ativado" if not muted else "Silenciado",
                        "audio-volume-muted" if muted else "audio-volume-high",
                        not muted,
                        _set_app_unmuted,
                    ),
                    False, False, 0,
                )
        else:
            holder.pack_start(
                ui.make_card(
                    "Nenhum aplicativo reproduzindo áudio",
                    "Abra um vídeo ou música para ajustar o volume por programa",
                    "applications-multimedia",
                ),
                False, False, 0,
            )

        holder.show_all()

    ui.run_bg(_work, _done)


# =============================================================================
# 3. ENERGIA E BATERIA
# =============================================================================

_SLEEP_OPTIONS = [
    ("15", "15 minutos"),
    ("30", "30 minutos"),
    ("45", "45 minutos"),
    ("60", "1 hora"),
    ("120", "2 horas"),
    ("180", "3 horas"),
    ("14", "Nunca"),
]

_LID_OPTIONS = [
    ("0", "Desligar a tela"),
    ("1", "Suspender"),
    ("2", "Hibernar"),
    ("3", "Bloquear a tela"),
]

_POWER_BTN_OPTIONS = [
    ("0", "Não fazer nada"),
    ("1", "Suspender"),
    ("2", "Hibernar"),
    ("3", "Perguntar"),
    ("4", "Desligar"),
]

_PROFILE_LABELS = {
    "power-saver": "Economia de energia",
    "balanced": "Equilibrado",
    "performance": "Melhor desempenho",
}


def _read_sys(path):
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read().strip()
    except OSError:
        return None


def _read_sys_int(path):
    v = _read_sys(path)
    if v is None:
        return None
    try:
        return int(v)
    except ValueError:
        return None


def _read_battery_info():
    base = "/sys/class/power_supply"
    if not os.path.isdir(base):
        return None
    bats = sorted(d for d in glob.glob(os.path.join(base, "*")) if os.path.isfile(os.path.join(d, "capacity")))
    bat_dir = None
    for d in bats:
        if _read_sys(os.path.join(d, "type")) == "Battery":
            bat_dir = d
            break
    if not bat_dir:
        return None

    cap = _read_sys_int(os.path.join(bat_dir, "capacity"))
    status_raw = (_read_sys(os.path.join(bat_dir, "status")) or "Unknown").lower()
    status_map = {
        "charging": "Carregando",
        "discharging": "Usando a bateria",
        "full": "Totalmente carregada",
        "not charging": "Conectada (sem carregar)",
    }
    status_pt = status_map.get(status_raw, "Estado desconhecido")

    # Energia / carga e saúde
    e_now = _read_sys_int(os.path.join(bat_dir, "energy_now"))
    e_full = _read_sys_int(os.path.join(bat_dir, "energy_full"))
    e_design = _read_sys_int(os.path.join(bat_dir, "energy_full_design"))
    p_now = _read_sys_int(os.path.join(bat_dir, "power_now"))

    if e_full is None or e_design is None:
        c_now = _read_sys_int(os.path.join(bat_dir, "charge_now"))
        c_full = _read_sys_int(os.path.join(bat_dir, "charge_full"))
        c_design = _read_sys_int(os.path.join(bat_dir, "charge_full_design"))
        i_now = _read_sys_int(os.path.join(bat_dir, "current_now"))
        if c_full is not None and c_design is not None:
            e_now, e_full, e_design, p_now = c_now, c_full, c_design, i_now

    health_pct = None
    if e_full and e_design and e_design > 0:
        health_pct = min(100, int(round(e_full * 100.0 / e_design)))

    time_str = ""
    if p_now and p_now > 0 and e_now is not None and e_full is not None:
        if status_raw == "discharging":
            hours = e_now / float(p_now)
            mins = int(round(hours * 60))
            if 0 < mins < 6000:
                time_str = f"Aproximadamente {mins // 60} h {mins % 60:02d} min restantes"
        elif status_raw == "charging" and e_full > e_now:
            hours = (e_full - e_now) / float(p_now)
            mins = int(round(hours * 60))
            if 0 < mins < 6000:
                time_str = f"Aproximadamente {mins // 60} h {mins % 60:02d} min até carregar"

    return {
        "percent": cap if cap is not None else 0,
        "status": status_pt,
        "time_str": time_str,
        "health": health_pct,
    }


def _read_power_profiles():
    if not shutil.which("powerprofilesctl"):
        return [], ""
    rc, out, _ = _run_c(["powerprofilesctl", "list"], timeout=5)
    if rc != 0 or not out:
        return [], ""
    profiles = []
    active = ""
    for line in out.splitlines():
        m = re.match(r"^\s*(\*?)\s*([a-z0-9-]+):\s*$", line)
        if m:
            pid = m.group(2)
            profiles.append((pid, _PROFILE_LABELS.get(pid, pid)))
            if m.group(1) == "*":
                active = pid
    if not active:
        rc2, cur, _ = _run_c(["powerprofilesctl", "get"], timeout=5)
        if rc2 == 0 and cur:
            active = cur.strip()
    return profiles, active


def build_energia(app, box):
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    holder.pack_start(ui.loading(), False, False, 0)
    box.pack_start(holder, False, False, 0)

    def _work():
        bat = _read_battery_info()
        profiles, active_profile = _read_power_profiles()
        sleep_bat = _xget_int("xfce4-power-manager", "/xfce4-power-manager/inactivity-on-battery", 15)
        sleep_ac = _xget_int("xfce4-power-manager", "/xfce4-power-manager/inactivity-on-ac", 30)
        lid_bat = _xget_int("xfce4-power-manager", "/xfce4-power-manager/lid-action-on-battery", 1)
        lid_ac = _xget_int("xfce4-power-manager", "/xfce4-power-manager/lid-action-on-ac", 1)
        pwr_btn = _xget_int("xfce4-power-manager", "/xfce4-power-manager/power-button-action", 3)
        return {
            "bat": bat,
            "profiles": profiles,
            "active_profile": active_profile,
            "sleep_bat": sleep_bat,
            "sleep_ac": sleep_ac,
            "lid_bat": lid_bat,
            "lid_ac": lid_ac,
            "pwr_btn": pwr_btn,
        }

    def _done(data, err):
        if not ui.alive(box):
            return
        _clear_box(holder)
        if err or not data:
            holder.pack_start(
                ui.make_card("Não foi possível carregar energia e bateria", str(err or ""), "dialog-warning"),
                False, False, 0,
            )
            holder.show_all()
            return

        bat = data["bat"]
        if bat is not None:
            holder.pack_start(ui.section("Bateria"), False, False, 0)
            bar = _make_progress_bar(bat["percent"] / 100.0, f"{bat['percent']}%")
            bar.set_size_request(180, -1)
            sub_parts = [bat["status"]]
            if bat["time_str"]:
                sub_parts.append(bat["time_str"])
            holder.pack_start(
                ui.make_card(
                    f"Nível da bateria: {bat['percent']}%",
                    " • ".join(sub_parts),
                    "battery",
                    right_widget=bar,
                ),
                False, False, 0,
            )
            if bat["health"] is not None:
                if bat["health"] >= 80:
                    cond = "Boa condição"
                elif bat["health"] >= 60:
                    cond = "Desgaste moderado"
                else:
                    cond = "Capacidade reduzida"
                holder.pack_start(
                    ui.make_card(
                        "Saúde da bateria",
                        f"{bat['health']}% da capacidade original • {cond}",
                        "battery-good" if bat["health"] >= 80 else "battery-caution",
                    ),
                    False, False, 0,
                )

        # Modo de energia
        if data["profiles"]:
            holder.pack_start(ui.section("Modo de energia"), False, False, 0)

            def _set_profile(pid):
                rc, _, err_msg = _run_c(["powerprofilesctl", "set", pid], timeout=6)
                if rc != 0:
                    raise RuntimeError(err_msg or "Não foi possível alterar o modo de energia.")
                return True

            holder.pack_start(
                ui.combo_row(
                    "Modo de energia",
                    "Equilibre desempenho e economia de bateria",
                    "preferences-system-power",
                    data["profiles"],
                    data["active_profile"] or data["profiles"][0][0],
                    _set_profile,
                ),
                False, False, 0,
            )

        # Suspensão
        holder.pack_start(ui.section("Tela e suspensão"), False, False, 0)

        def _pick_sleep(val):
            try:
                v = int(val)
            except (TypeError, ValueError):
                return "30"
            if v <= 14:
                return "14"
            s = str(v)
            return s if any(k == s for k, _ in _SLEEP_OPTIONS) else "30"

        def _set_sleep_bat(val):
            if not ui.xset("xfce4-power-manager", "/xfce4-power-manager/inactivity-on-battery", "uint", int(val)):
                raise RuntimeError("Não foi possível alterar o tempo de suspensão na bateria.")
            return True

        def _set_sleep_ac(val):
            if not ui.xset("xfce4-power-manager", "/xfce4-power-manager/inactivity-on-ac", "uint", int(val)):
                raise RuntimeError("Não foi possível alterar o tempo de suspensão na tomada.")
            return True

        holder.pack_start(
            ui.combo_row(
                "Suspender na bateria após",
                "Tempo sem uso antes de entrar em suspensão",
                "battery",
                _SLEEP_OPTIONS,
                _pick_sleep(data["sleep_bat"]),
                _set_sleep_bat,
            ),
            False, False, 0,
        )
        holder.pack_start(
            ui.combo_row(
                "Suspender na tomada após",
                "Tempo sem uso com o carregador conectado",
                "ac-adapter",
                _SLEEP_OPTIONS,
                _pick_sleep(data["sleep_ac"]),
                _set_sleep_ac,
            ),
            False, False, 0,
        )

        # Botões e tampa
        holder.pack_start(ui.section("Botões e tampa"), False, False, 0)

        def _set_lid_bat(val):
            if not ui.xset("xfce4-power-manager", "/xfce4-power-manager/lid-action-on-battery", "uint", int(val)):
                raise RuntimeError("Não foi possível alterar a ação da tampa na bateria.")
            return True

        def _set_lid_ac(val):
            if not ui.xset("xfce4-power-manager", "/xfce4-power-manager/lid-action-on-ac", "uint", int(val)):
                raise RuntimeError("Não foi possível alterar a ação da tampa na tomada.")
            return True

        def _set_pwr_btn(val):
            if not ui.xset("xfce4-power-manager", "/xfce4-power-manager/power-button-action", "uint", int(val)):
                raise RuntimeError("Não foi possível alterar a ação do botão de energia.")
            return True

        if bat is not None:
            lid_bat_s = str(data["lid_bat"]) if str(data["lid_bat"]) in ("0", "1", "2", "3") else "1"
            lid_ac_s = str(data["lid_ac"]) if str(data["lid_ac"]) in ("0", "1", "2", "3") else "1"
            holder.pack_start(
                ui.combo_row(
                    "Ao fechar a tampa (bateria)",
                    "O que acontece ao abaixar a tela fora da tomada",
                    "computer",
                    _LID_OPTIONS,
                    lid_bat_s,
                    _set_lid_bat,
                ),
                False, False, 0,
            )
            holder.pack_start(
                ui.combo_row(
                    "Ao fechar a tampa (tomada)",
                    "O que acontece ao abaixar a tela com carregador",
                    "computer",
                    _LID_OPTIONS,
                    lid_ac_s,
                    _set_lid_ac,
                ),
                False, False, 0,
            )

        pwr_s = str(data["pwr_btn"]) if str(data["pwr_btn"]) in ("0", "1", "2", "3", "4") else "3"
        holder.pack_start(
            ui.combo_row(
                "Ao apertar o botão de energia",
                "Escolha a ação padrão do botão físico de ligar",
                "system-shutdown",
                _POWER_BTN_OPTIONS,
                pwr_s,
                _set_pwr_btn,
            ),
            False, False, 0,
        )

        holder.show_all()

    ui.run_bg(_work, _done)


# =============================================================================
# 4. ARMAZENAMENTO
# =============================================================================

def _resolve_user_dir(xdg_key, fallback_names):
    home = os.path.expanduser("~")
    cfg = os.path.join(home, ".config", "user-dirs.dirs")
    if os.path.isfile(cfg):
        try:
            with open(cfg, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith(f"{xdg_key}="):
                        val = line.split("=", 1)[1].strip().strip('"')
                        val = val.replace("$HOME", home)
                        if os.path.isdir(val):
                            return val
        except OSError:
            pass
    for name in fallback_names:
        cand = os.path.join(home, name)
        if os.path.isdir(cand):
            return cand
    return os.path.join(home, fallback_names[0])


def _du_size_bytes(path):
    if not path or not os.path.exists(path):
        return 0
    rc, out, _ = _run_c(["du", "-sb", path], timeout=20)
    if rc == 0 and out:
        first = out.split()[0]
        try:
            return int(first)
        except ValueError:
            pass
    return 0


def _list_external_drives():
    rc, out, _ = _run_c(["lsblk", "-J", "-o", "NAME,LABEL,MOUNTPOINT,SIZE,TRAN,RM,HOTPLUG,TYPE"], timeout=6)
    if rc != 0 or not out:
        return []
    try:
        data = json.loads(out)
    except Exception:
        return []
    drives = []

    system_mps = ("/", "/boot", "/boot/efi", "/home", "[SWAP]")

    def _has_system_mp(node):
        if (node.get("mountpoint") or "") in system_mps:
            return True
        return any(_has_system_mp(ch) for ch in (node.get("children") or []))

    def _walk(nodes, parent_ext=False):
        for n in nodes or []:
            ntype = n.get("type", "")
            tran = (n.get("tran") or "").lower()
            rm = bool(n.get("rm"))
            hotplug = bool(n.get("hotplug"))
            mp = n.get("mountpoint") or ""
            is_ext = parent_ext or tran == "usb" or rm or hotplug or mp.startswith(("/media/", "/run/media/"))
            if ntype in ("part", "disk") and is_ext and mp and mp not in system_mps:
                name = n.get("name", "")
                label = n.get("label") or os.path.basename(mp) or name
                size = n.get("size") or ""
                drives.append({
                    "dev": f"/dev/{name}",
                    "name": label,
                    "mountpoint": mp,
                    "size": size,
                    "is_part": ntype == "part",
                })
            if n.get("children"):
                _walk(n.get("children"), is_ext)

    non_system = [n for n in data.get("blockdevices", []) if not _has_system_mp(n)]
    _walk(non_system, False)
    return drives


def build_armazenamento(app, box):
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    box.pack_start(holder, False, False, 0)

    # Uso do disco principal (imediato)
    holder.pack_start(ui.section("Disco local"), False, False, 0)
    try:
        du_root = shutil.disk_usage("/")
        used = du_root.total - du_root.free
        frac = used / float(du_root.total) if du_root.total > 0 else 0.0
        bar = _make_progress_bar(frac, f"{int(round(frac * 100))}% em uso")
        bar.set_size_request(200, -1)
        holder.pack_start(
            ui.make_card(
                "Espaço em disco",
                f"{_fmt_bytes(used)} usados de {_fmt_bytes(du_root.total)} • {_fmt_bytes(du_root.free)} livres",
                "drive-harddisk",
                right_widget=bar,
            ),
            False, False, 0,
        )
    except OSError:
        holder.pack_start(
            ui.make_card("Espaço em disco", "Não foi possível ler o uso do disco", "drive-harddisk"),
            False, False, 0,
        )

    # Seção de pastas (preenchida em thread)
    holder.pack_start(ui.section("Pastas do usuário"), False, False, 0)
    folders_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    folders_box.pack_start(ui.loading(), False, False, 0)
    holder.pack_start(folders_box, False, False, 0)

    # Seção de discos externos (preenchida em thread)
    holder.pack_start(ui.section("Discos externos e pendrives"), False, False, 0)
    drives_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    drives_box.pack_start(ui.loading(), False, False, 0)
    holder.pack_start(drives_box, False, False, 0)

    # Limpeza
    holder.pack_start(ui.section("Limpeza"), False, False, 0)

    def _empty_trash(_b):
        if not ui.confirm(
            app,
            "Esvaziar a Lixeira?",
            "Todos os arquivos na Lixeira serão apagados de forma permanente.",
            ok="Esvaziar Lixeira",
            danger=True,
        ):
            return

        def _work():
            return _run_c(["gio", "trash", "--empty"], timeout=20)

        def _done(res, err):
            if not ui.alive(box):
                return
            if err or not res or res[0] != 0:
                ui.error(app, "Não foi possível esvaziar a Lixeira", str(err or (res[2] if res else "")))
                return
            ui.info(app, "Lixeira vazia", "Todos os itens da Lixeira foram removidos.")
            app.reload_page()

        ui.run_bg(_work, _done)

    trash_btn = ui.button("Esvaziar Lixeira", _empty_trash, danger=True)
    holder.pack_start(
        ui.make_card(
            "Lixeira",
            "Remove permanentemente os arquivos apagados",
            "user-trash",
            right_widget=trash_btn,
        ),
        False, False, 0,
    )

    thumb_dir = os.path.expanduser("~/.cache/thumbnails")

    def _clear_thumbs(_b):
        if not ui.confirm(
            app,
            "Limpar miniaturas em cache?",
            "As miniaturas de fotos e vídeos serão apagadas e criadas novamente quando você abrir as pastas.",
            ok="Limpar agora",
            danger=False,
        ):
            return

        def _work():
            if os.path.isdir(thumb_dir):
                for entry in os.listdir(thumb_dir):
                    full = os.path.join(thumb_dir, entry)
                    try:
                        if os.path.isdir(full):
                            shutil.rmtree(full)
                        else:
                            os.remove(full)
                    except OSError:
                        pass
            return True

        def _done(_res, err):
            if not ui.alive(box):
                return
            if err:
                ui.error(app, "Falha ao limpar miniaturas", str(err))
                return
            ui.info(app, "Miniaturas limpas", "O cache de miniaturas foi removido.")
            app.reload_page()

        ui.run_bg(_work, _done)

    thumb_card = ui.make_card(
        "Miniaturas em cache",
        "Libera espaço removendo pré-visualizações antigas de imagens",
        "image-x-generic",
        right_widget=ui.button("Limpar cache", _clear_thumbs),
    )
    holder.pack_start(thumb_card, False, False, 0)

    def _work_folders():
        home = os.path.expanduser("~")
        items = [
            ("Documentos", _resolve_user_dir("XDG_DOCUMENTS_DIR", ("Documentos", "Documents")), "folder-documents"),
            ("Downloads", _resolve_user_dir("XDG_DOWNLOAD_DIR", ("Downloads",)), "folder-download"),
            ("Imagens", _resolve_user_dir("XDG_PICTURES_DIR", ("Imagens", "Pictures")), "folder-pictures"),
            ("Vídeos", _resolve_user_dir("XDG_VIDEOS_DIR", ("Vídeos", "Videos")), "folder-videos"),
            ("Lixeira", os.path.join(home, ".local", "share", "Trash"), "user-trash"),
        ]
        results = []
        for label, path, icon in items:
            results.append((label, path, icon, _du_size_bytes(path)))
        thumbs_size = _du_size_bytes(thumb_dir)
        drives = _list_external_drives()
        return {"folders": results, "thumbs_size": thumbs_size, "drives": drives}

    def _done_folders(data, err):
        if not ui.alive(box):
            return
        _clear_box(folders_box)
        _clear_box(drives_box)
        if err or not data:
            folders_box.pack_start(ui.make_card("Erro ao calcular pastas", str(err or ""), "dialog-warning"), False, False, 0)
            drives_box.pack_start(ui.make_card("Erro ao listar discos", str(err or ""), "dialog-warning"), False, False, 0)
            holder.show_all()
            return

        for label, _path, icon, sz in data["folders"]:
            folders_box.pack_start(
                ui.make_card(label, "Pasta pessoal", icon, right_widget=_make_value_label(_fmt_bytes(sz))),
                False, False, 0,
            )

        if hasattr(thumb_card, "_subtitle_label") and thumb_card._subtitle_label is not None:
            thumb_card._subtitle_label.set_text(
                f"Ocupando {_fmt_bytes(data['thumbs_size'])} • Pode ser limpo com segurança"
            )

        drives = data["drives"]
        if not drives:
            drives_box.pack_start(
                ui.make_card("Nenhum disco externo conectado", "Conecte um pendrive ou HD externo para gerenciar aqui", "drive-removable-media"),
                False, False, 0,
            )
        else:
            for dr in drives:
                def _eject(_b, drv=dr):
                    if not ui.confirm(
                        app,
                        f"Ejetar {drv['name']}?",
                        "Certifique-se de que nenhum arquivo deste dispositivo está aberto antes de remover.",
                        ok="Ejetar",
                        danger=False,
                    ):
                        return

                    def _do_eject():
                        rc, _, err_msg = _run_c(["udisksctl", "unmount", "-b", drv["dev"]], timeout=15)
                        if rc != 0:
                            return rc, err_msg, -1
                        target_dev = drv["dev"]
                        rc_pk, out_pk, _ = _run_c(["lsblk", "-no", "PKNAME", drv["dev"]], timeout=5)
                        pkname = out_pk.strip().splitlines()[0].strip() if (rc_pk == 0 and out_pk.strip()) else ""
                        if pkname:
                            target_dev = f"/dev/{pkname}"
                        rc_po, _, err_po = _run_c(["udisksctl", "power-off", "-b", target_dev], timeout=10)
                        return 0, err_po, rc_po

                    def _after_eject(res, e):
                        if not ui.alive(box):
                            return
                        if e or not res or res[0] != 0:
                            ui.error(
                                app,
                                "Não foi possível ejetar o disco",
                                str(e or (res[1] if res else "Feche os arquivos abertos nele e tente novamente.")),
                            )
                            return
                        if res[2] == 0:
                            ui.info(app, "Pode desconectar", f"{drv['name']} foi desmontado e desligado com segurança. Você já pode desconectar o dispositivo.")
                        else:
                            ui.info(
                                app,
                                "Dispositivo desmontado, mas ainda em uso",
                                f"{drv['name']} foi desmontado, mas o dispositivo ainda está em uso e não pôde ser desligado.",
                            )
                        app.reload_page()

                    ui.run_bg(_do_eject, _after_eject)

                drives_box.pack_start(
                    ui.make_card(
                        dr["name"],
                        f"Tamanho: {dr['size'] or 'Desconhecido'}",
                        "drive-removable-media",
                        right_widget=ui.button("Ejetar", _eject),
                    ),
                    False, False, 0,
                )

        holder.show_all()

    ui.run_bg(_work_folders, _done_folders)


# =============================================================================
# 5. NOTIFICAÇÕES
# =============================================================================

_NOTIFY_POS_STR = [
    ("top-right", "Canto superior direito"),
    ("bottom-right", "Canto inferior direito"),
    ("top-left", "Canto superior esquerdo"),
    ("bottom-left", "Canto inferior esquerdo"),
]

_NOTIFY_POS_INT = [
    ("0", "Canto superior esquerdo"),
    ("1", "Canto inferior esquerdo"),
    ("2", "Canto superior direito"),
    ("3", "Canto inferior direito"),
]


def build_notificacoes(app, box):
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    holder.pack_start(ui.loading(), False, False, 0)
    box.pack_start(holder, False, False, 0)

    def _work():
        dnd = _xget_bool("xfce4-notifyd", "/do-not-disturb", False)
        raw_loc = ui.xget("xfce4-notifyd", "/notify-location", "top-right")
        timeout = _xget_int("xfce4-notifyd", "/expire-timeout", 5)
        known = _xget_str_list("xfce4-notifyd", "/applications/known_applications")
        muted = _xget_str_list("xfce4-notifyd", "/applications/muted_applications")
        return {
            "dnd": dnd,
            "raw_loc": str(raw_loc).strip() if raw_loc is not None else "top-right",
            "timeout": max(2, min(30, timeout if timeout > 0 else 5)),
            "known": known,
            "muted": muted,
        }

    def _done(data, err):
        if not ui.alive(box):
            return
        _clear_box(holder)
        if err or not data:
            holder.pack_start(
                ui.make_card("Não foi possível carregar as notificações", str(err or ""), "dialog-warning"),
                False, False, 0,
            )
            holder.show_all()
            return

        holder.pack_start(ui.section("Notificações"), False, False, 0)

        def _set_dnd(active):
            if not ui.xset("xfce4-notifyd", "/do-not-disturb", "bool", bool(active)):
                raise RuntimeError("Não foi possível alterar o modo Não perturbe.")
            return True

        holder.pack_start(
            ui.switch_row(
                "Não perturbe",
                "Silencie avisos na tela enquanto você estiver ocupado",
                "notifications-disabled",
                data["dnd"],
                _set_dnd,
            ),
            False, False, 0,
        )

        # Compatível com xfce4-notifyd antigo (int 0..3) e novo (string top-right etc.)
        raw_loc = data["raw_loc"]
        uses_int = raw_loc.isdigit()
        pos_opts = _NOTIFY_POS_INT if uses_int else _NOTIFY_POS_STR
        active_pos = raw_loc if any(k == raw_loc for k, _ in pos_opts) else ("2" if uses_int else "top-right")

        def _set_pos(val):
            ok = (
                ui.xset("xfce4-notifyd", "/notify-location", "int", int(val))
                if uses_int
                else ui.xset("xfce4-notifyd", "/notify-location", "string", str(val))
            )
            if not ok:
                raise RuntimeError("Não foi possível alterar a posição das notificações.")
            return True

        holder.pack_start(
            ui.combo_row(
                "Posição na tela",
                "Escolha o canto onde as notificações aparecem",
                "preferences-desktop-display",
                pos_opts,
                active_pos,
                _set_pos,
            ),
            False, False, 0,
        )

        def _set_timeout(val):
            if not ui.xset("xfce4-notifyd", "/expire-timeout", "int", int(val)):
                raise RuntimeError("Não foi possível alterar o tempo de exibição das notificações.")
            return True

        holder.pack_start(
            ui.slider_row(
                "Tempo de exibição (segundos)",
                "Por quanto tempo cada aviso fica visível",
                "preferences-system-time",
                data["timeout"], 2, 30, 1,
                _set_timeout,
            ),
            False, False, 0,
        )

        # Por aplicativo (se houver lista registrada)
        known = data["known"]
        muted_set = set(data["muted"])
        holder.pack_start(ui.section("Notificações de aplicativos"), False, False, 0)
        if known:
            for app_name in sorted(set(known), key=lambda s: s.lower()):
                is_enabled = app_name not in muted_set

                def _toggle_app(active, name=app_name):
                    cur_muted = set(_xget_str_list("xfce4-notifyd", "/applications/muted_applications"))
                    if active:
                        cur_muted.discard(name)
                    else:
                        cur_muted.add(name)
                    if not _xset_str_list("xfce4-notifyd", "/applications/muted_applications", sorted(cur_muted)):
                        raise RuntimeError(f"Não foi possível alterar as notificações de {name}.")
                    return True

                holder.pack_start(
                    ui.switch_row(
                        app_name,
                        "Permitir avisos deste aplicativo",
                        "preferences-system-notifications",
                        is_enabled,
                        _toggle_app,
                    ),
                    False, False, 0,
                )
        else:
            holder.pack_start(
                ui.make_card(
                    "Nenhum aplicativo registrado ainda",
                    "Os aplicativos aparecerão aqui depois de enviarem uma notificação",
                    "preferences-system-notifications",
                ),
                False, False, 0,
            )

        holder.show_all()

    ui.run_bg(_work, _done)


# =============================================================================
# 6. MULTITAREFA
# =============================================================================

def build_multitarefa(app, box):
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    holder.pack_start(ui.loading(), False, False, 0)
    box.pack_start(holder, False, False, 0)

    def _work():
        tile_on_move = _xget_bool("xfwm4", "/general/tile_on_move", True)
        cycle_preview = _xget_bool("xfwm4", "/general/cycle_preview", True)
        ws_count = _xget_int("xfwm4", "/general/workspace_count", 4)
        return {
            "tile_on_move": tile_on_move,
            "cycle_preview": cycle_preview,
            "ws_count": max(1, min(8, ws_count)),
        }

    def _done(data, err):
        if not ui.alive(box):
            return
        _clear_box(holder)
        if err or not data:
            holder.pack_start(
                ui.make_card("Não foi possível carregar multitarefa", str(err or ""), "dialog-warning"),
                False, False, 0,
            )
            holder.show_all()
            return

        holder.pack_start(ui.section("Janelas"), False, False, 0)

        def _set_tile(active):
            if not ui.xset("xfwm4", "/general/tile_on_move", "bool", bool(active)):
                raise RuntimeError("Não foi possível alterar o encaixe de janelas.")
            return True

        holder.pack_start(
            ui.switch_row(
                "Encaixar janelas",
                "Organize janelas automaticamente ao arrastá-las para as bordas da tela",
                "view-grid-symbolic",
                data["tile_on_move"],
                _set_tile,
            ),
            False, False, 0,
        )

        def _set_preview(active):
            if not ui.xset("xfwm4", "/general/cycle_preview", "bool", bool(active)):
                raise RuntimeError("Não foi possível alterar a prévia do Alt+Tab.")
            return True

        holder.pack_start(
            ui.switch_row(
                "Alt+Tab com prévia",
                "Mostrar miniatura das janelas ao alternar com Alt+Tab",
                "preferences-system-windows",
                data["cycle_preview"],
                _set_preview,
            ),
            False, False, 0,
        )

        holder.pack_start(ui.section("Áreas de trabalho"), False, False, 0)

        def _set_ws(val):
            if not ui.xset("xfwm4", "/general/workspace_count", "int", int(val)):
                raise RuntimeError("Não foi possível alterar o número de áreas de trabalho.")
            return True

        holder.pack_start(
            ui.slider_row(
                "Número de áreas de trabalho",
                "Separe seus programas em diferentes áreas virtuais",
                "preferences-desktop",
                data["ws_count"], 1, 8, 1,
                _set_ws,
            ),
            False, False, 0,
        )

        holder.show_all()

    ui.run_bg(_work, _done)


# =============================================================================
# REGISTRO DE PÁGINAS (CONTRATO)
# =============================================================================

PAGES = {
    "tela": ("Tela", "Brilho, resolução, orientação, várias telas e tamanho do texto", build_tela),
    "som": ("Som", "Dispositivos de saída e entrada, volume por aplicativo e teste de som", build_som),
    "energia": ("Energia e bateria", "Nível e saúde da bateria, modo de energia, suspensão, tampa e botão de energia", build_energia),
    "armazenamento": ("Armazenamento", "Uso do disco, pastas, discos externos, Lixeira e cache de miniaturas", build_armazenamento),
    "notificacoes": ("Notificações", "Não perturbe, posição, tempo de exibição e avisos por aplicativo", build_notificacoes),
    "multitarefa": ("Multitarefa", "Encaixar janelas, prévia do Alt+Tab e áreas de trabalho", build_multitarefa),
}
