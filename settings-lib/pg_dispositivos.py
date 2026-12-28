#!/usr/bin/env python3
"""
Páginas internas de "Bluetooth e dispositivos" para o app Configurações.
Segue o contrato definido em CONTRATO.md (GTK 3, Python 3.12, módulo ui).
"""
import json
import os
import re
import subprocess

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib

import ui

_MAC_RE = re.compile(r"^[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}$")
_PRINTER_RE = re.compile(r"^[A-Za-z0-9_.+-]+$")
_JOB_RE = re.compile(r"^[A-Za-z0-9_.+-]+-\d+$")
_DEV_NAME_RE = re.compile(r"[^A-Za-z0-9_ -]")
_BLK_NAME_RE = re.compile(r"^[a-zA-Z0-9_-]+$")


def _sanitize_xfconf_dev(name):
    return _DEV_NAME_RE.sub("", str(name or "").strip()).replace(" ", "_")


def _launch_app(app, cmd, friendly_name):
    try:
        subprocess.Popen(cmd, start_new_session=True)
    except (FileNotFoundError, OSError):
        ui.error(
            app,
            f"Não foi possível abrir {friendly_name}",
            "O aplicativo necessário não está disponível neste computador.",
        )


def _clear_box(box):
    for child in box.get_children():
        box.remove(child)


def _set_box_content(box, widgets):
    _clear_box(box)
    for w in widgets:
        box.pack_start(w, False, False, 0)
    box.show_all()


def _parse_bool(val, default=False):
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in ("true", "1", "yes", "sim", "on")


def _parse_int(val, default=0):
    try:
        return int(round(float(str(val).strip())))
    except (TypeError, ValueError):
        return default


def _parse_float(val, default=0.0):
    try:
        return float(str(val).strip().replace(",", "."))
    except (TypeError, ValueError):
        return default


# ==============================================================================
# 1. BLUETOOTH
# ==============================================================================

def _bt_get_powered():
    rc, out, _ = ui.run(["bluetoothctl", "show"], timeout=5)
    if rc != 0:
        return False, False
    m = re.search(r"Powered:\s*(yes|no)", out, re.IGNORECASE)
    if not m:
        return True, False
    return True, m.group(1).lower() == "yes"


def _bt_parse_devices(out):
    devices = {}
    for line in (out or "").splitlines():
        m = re.match(r"^\s*Device\s+([0-9A-Fa-f:]{17})\s*(.*)$", line)
        if m:
            mac = m.group(1).upper()
            name = m.group(2).strip() or mac
            devices[mac] = name
    return devices


def _bt_get_devices():
    rc_p, out_p, _ = ui.run(["bluetoothctl", "devices", "Paired"], timeout=5)
    if rc_p != 0:
        # Compatibilidade com versões mais antigas do BlueZ
        _, out_p, _ = ui.run(["bluetoothctl", "paired-devices"], timeout=5)
    paired_map = _bt_parse_devices(out_p)

    _, out_all, _ = ui.run(["bluetoothctl", "devices"], timeout=5)
    all_map = _bt_parse_devices(out_all)

    paired = []
    for mac, name in sorted(paired_map.items(), key=lambda x: x[1].lower()):
        connected = False
        rc_i, info_out, _ = ui.run(["bluetoothctl", "info", mac], timeout=4)
        if rc_i == 0 and re.search(r"Connected:\s*yes", info_out, re.IGNORECASE):
            connected = True
        paired.append({"mac": mac, "name": name, "connected": connected})

    nearby = []
    for mac, name in sorted(all_map.items(), key=lambda x: x[1].lower()):
        if mac not in paired_map:
            nearby.append({"mac": mac, "name": name})

    return paired, nearby


def _bt_action(action, mac):
    if not _MAC_RE.match(mac or ""):
        return False, "Endereço de dispositivo inválido."
    if action == "connect":
        rc, out, err = ui.run(["bluetoothctl", "connect", mac], timeout=12)
        return rc == 0, err or out
    if action == "disconnect":
        rc, out, err = ui.run(["bluetoothctl", "disconnect", mac], timeout=10)
        return rc == 0, err or out
    if action == "pair":
        ui.run(["bluetoothctl", "trust", mac], timeout=6)
        rc, out, err = ui.run(["bluetoothctl", "pair", mac], timeout=15)
        if rc == 0:
            ui.run(["bluetoothctl", "connect", mac], timeout=12)
        return rc == 0, err or out
    if action == "remove":
        rc, out, err = ui.run(["bluetoothctl", "remove", mac], timeout=10)
        return rc == 0, err or out
    return False, "Ação desconhecida."


def build_bluetooth(app, box):
    state = {"active": True, "scanning": False, "timer_id": None}

    def _stop_scan_bg():
        if state["scanning"]:
            state["scanning"] = False
            ui.run_bg(lambda: ui.run(["bluetoothctl", "scan", "off"], timeout=4))

    def _on_destroy(_w):
        state["active"] = False
        if state["timer_id"] is not None:
            try:
                GLib.source_remove(state["timer_id"])
            except Exception:
                pass
            state["timer_id"] = None
        _stop_scan_bg()

    box.connect("destroy", _on_destroy)

    status_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

    status_box.pack_start(ui.loading(), False, False, 0)
    box.pack_start(status_box, False, False, 0)
    box.pack_start(list_box, False, False, 0)

    def _render_lists(paired, nearby, powered):
        if not ui.alive(box) or not state["active"]:
            return
        widgets = []
        if not powered:
            widgets.append(
                ui.make_card(
                    "Bluetooth desligado",
                    "Ative o interruptor acima para conectar fones, caixas de som ou outros aparelhos.",
                    "bluetooth-disabled",
                )
            )
            _set_box_content(list_box, widgets)
            return

        widgets.append(ui.section("Dispositivos pareados"))
        if not paired:
            widgets.append(
                ui.make_card(
                    "Nenhum dispositivo pareado",
                    "Quando você parear um aparelho, ele aparecerá aqui.",
                    "bluetooth",
                )
            )
        else:
            for dev in paired:
                mac = dev["mac"]
                name = dev["name"]
                connected = dev["connected"]
                btn_row = Gtk.Box(spacing=6)
                if connected:
                    b_disc = ui.button(
                        "Desconectar",
                        lambda _b, m=mac, n=name: _run_bt_op("disconnect", m, n),
                    )
                    btn_row.pack_start(b_disc, False, False, 0)
                else:
                    b_conn = ui.button(
                        "Conectar",
                        lambda _b, m=mac, n=name: _run_bt_op("connect", m, n),
                        primary=True,
                    )
                    btn_row.pack_start(b_conn, False, False, 0)
                b_rem = ui.button(
                    "Remover",
                    lambda _b, m=mac, n=name: _confirm_remove(m, n),
                    danger=True,
                )
                btn_row.pack_start(b_rem, False, False, 0)
                widgets.append(
                    ui.make_card(
                        name,
                        "Conectado" if connected else "Pareado • Desconectado",
                        "audio-headphones" if connected else "bluetooth",
                        right_widget=btn_row,
                    )
                )

        scan_hdr = Gtk.Box(spacing=8)
        scan_hdr.pack_start(ui.section("Dispositivos próximos"), True, True, 0)
        scan_label = "Procurando..." if state["scanning"] else "Procurar dispositivos"
        scan_btn = ui.button(scan_label, lambda _b: _start_scan(), primary=not state["scanning"])
        scan_btn.set_sensitive(not state["scanning"])
        scan_hdr.pack_end(scan_btn, False, False, 0)
        widgets.append(scan_hdr)

        if not nearby:
            msg = (
                "Procurando aparelhos por perto (até 12 segundos)..."
                if state["scanning"]
                else "Clique em \"Procurar dispositivos\" para buscar aparelhos ligados e visíveis."
            )
            widgets.append(ui.make_card("Nenhum dispositivo encontrado", msg, "bluetooth"))
        else:
            for dev in nearby:
                mac = dev["mac"]
                name = dev["name"]
                b_pair = ui.button(
                    "Parear",
                    lambda _b, m=mac, n=name: _run_bt_op("pair", m, n),
                    primary=True,
                )
                widgets.append(
                    ui.make_card(
                        name,
                        "Disponível para pareamento",
                        "bluetooth",
                        right_widget=b_pair,
                    )
                )

        _set_box_content(list_box, widgets)

    def _refresh_devices(powered=True):
        if not ui.alive(box) or not state["active"]:
            return
        if not powered:
            _render_lists([], [], False)
            return
        ui.run_bg(
            _bt_get_devices,
            done=lambda res, err: (
                _render_lists(res[0], res[1], True)
                if ui.alive(box) and state["active"] and not err and res
                else None
            ),
        )

    def _run_bt_op(action, mac, name):
        labels = {
            "connect": ("Conectando...", f"Não foi possível conectar a \"{name}\"."),
            "disconnect": ("Desconectando...", f"Não foi possível desconectar \"{name}\"."),
            "pair": ("Pareando...", f"Não foi possível parear \"{name}\". Verifique se ele está no modo de pareamento."),
            "remove": ("Removendo...", f"Não foi possível remover \"{name}\"."),
        }
        _ok_msg, fail_msg = labels.get(action, ("", "Falha na operação."))

        def _done(res, err):
            if not ui.alive(box) or not state["active"]:
                return
            ok = False if err else bool(res[0])
            if not ok:
                ui.error(app, "Bluetooth", fail_msg)
            _refresh_devices(True)

        ui.run_bg(lambda: _bt_action(action, mac), done=_done)

    def _confirm_remove(mac, name):
        if ui.confirm(
            app,
            "Remover dispositivo",
            f"Deseja remover \"{name}\" da lista de dispositivos pareados?",
            ok="Remover",
            danger=True,
        ):
            _run_bt_op("remove", mac, name)

    def _start_scan():
        if state["scanning"] or not ui.alive(box) or not state["active"]:
            return
        state["scanning"] = True
        ticks = {"n": 0}

        def _scan_work():
            ui.run(["bluetoothctl", "--timeout", "12", "scan", "on"], timeout=15)
            return True

        def _scan_done(_res, _err):
            state["scanning"] = False
            if state["timer_id"] is not None:
                try:
                    GLib.source_remove(state["timer_id"])
                except Exception:
                    pass
                state["timer_id"] = None
            if ui.alive(box) and state["active"]:
                _refresh_devices(True)

        def _poll():
            if not ui.alive(box) or not state["active"] or not state["scanning"]:
                state["timer_id"] = None
                return False
            ticks["n"] += 1
            _refresh_devices(True)
            if ticks["n"] >= 4:
                state["timer_id"] = None
                return False
            return True

        _refresh_devices(True)
        ui.run_bg(_scan_work, done=_scan_done)
        state["timer_id"] = GLib.timeout_add_seconds(3, _poll)

    def _load_initial():
        has_bt, powered = _bt_get_powered()
        return has_bt, powered

    def _on_initial(res, err):
        if not ui.alive(box) or not state["active"]:
            return
        if err or not res or not res[0]:
            _set_box_content(
                status_box,
                [
                    ui.make_card(
                        "Bluetooth indisponível",
                        "Não foi encontrado um adaptador Bluetooth ativo neste computador.",
                        "bluetooth-disabled",
                    )
                ],
            )
            _clear_box(list_box)
            return

        powered = res[1]

        def _toggle_bt(on):
            rc, _o, _e = ui.run(["bluetoothctl", "power", "on" if on else "off"], timeout=8)
            if rc != 0:
                return False
            if not on:
                _stop_scan_bg()
            GLib.idle_add(lambda: _refresh_devices(on) if ui.alive(box) and state["active"] else None)
            if on:
                GLib.idle_add(lambda: _start_scan() if ui.alive(box) and state["active"] else None)
            return True

        _set_box_content(
            status_box,
            [
                ui.switch_row(
                    "Bluetooth",
                    "Ligar ou desligar o rádio Bluetooth deste computador",
                    "bluetooth",
                    powered,
                    _toggle_bt,
                )
            ],
        )
        _refresh_devices(powered)

    ui.run_bg(_load_initial, done=_on_initial)


# ==============================================================================
# 2. IMPRESSORAS
# ==============================================================================

def _get_printers_and_queue():
    rc, out, _ = ui.run(["lpstat", "-p", "-d"], timeout=6)
    printers = []
    default_name = None
    if rc == 0:
        for line in out.splitlines():
            s = line.strip()
            m_def = re.match(r"^system default destination:\s*(\S+)", s, re.IGNORECASE)
            if m_def:
                default_name = m_def.group(1)
                continue
            m_p = re.match(r"^printer\s+(\S+)\s+(.*)$", s, re.IGNORECASE)
            if m_p:
                name = m_p.group(1)
                rest = m_p.group(2).lower()
                if "disabled" in rest:
                    status = "Desativada"
                elif "printing" in rest:
                    status = "Imprimindo"
                else:
                    status = "Pronta"
                printers.append({"name": name, "status": status})

    rc_q, q_out, _ = ui.run(["lpstat", "-o"], timeout=6)
    jobs = []
    if rc_q == 0:
        for line in q_out.splitlines():
            parts = line.strip().split()
            if len(parts) >= 2:
                jid = parts[0]
                printer = jid.rsplit("-", 1)[0] if "-" in jid else ""
                size = parts[2] if len(parts) >= 3 else ""
                jobs.append({"id": jid, "printer": printer, "user": parts[1], "size": size})

    return printers, default_name, jobs


def _find_test_page():
    for path in (
        "/usr/share/cups/data/testprint",
        "/usr/share/cups/data/default-testpage.pdf",
    ):
        if os.path.isfile(path):
            return path
    return None


def build_impressoras(app, box):
    selected = {"printer": None}

    add_btn = ui.button(
        "Adicionar impressora",
        lambda _b: _launch_app(app, ["system-config-printer"], "o assistente de impressoras"),
        primary=True,
    )
    box.pack_start(
        ui.make_card(
            "Adicionar uma impressora ou scanner",
            "Abra o assistente para conectar uma nova impressora por cabo ou Wi-Fi",
            "printer",
            right_widget=add_btn,
        ),
        False, False, 0,
    )

    content_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    content_box.pack_start(ui.loading(), False, False, 0)
    box.pack_start(content_box, False, False, 0)

    def _reload():
        if not ui.alive(box):
            return
        ui.run_bg(_get_printers_and_queue, done=_on_loaded)

    def _set_default(name):
        if not _PRINTER_RE.match(name or ""):
            return

        def _done(res, err):
            if not ui.alive(box):
                return
            if err or res[0] != 0:
                ui.error(app, "Impressora padrão", f"Não foi possível definir \"{name}\" como padrão.")
            else:
                ui.info(app, "Impressora padrão", f"\"{name}\" agora é a impressora padrão.")
            _reload()

        ui.run_bg(lambda: ui.run(["lpoptions", "-d", name], timeout=6), done=_done)

    def _print_test(name):
        if not _PRINTER_RE.match(name or ""):
            return
        test_file = _find_test_page()
        if not test_file:
            ui.error(app, "Página de teste", "O arquivo de página de teste não foi encontrado neste sistema.")
            return

        def _done(res, err):
            if not ui.alive(box):
                return
            if err or res[0] != 0:
                ui.error(app, "Página de teste", f"Não foi possível enviar a página de teste para \"{name}\".")
            else:
                ui.info(app, "Página de teste", f"Página de teste enviada para \"{name}\".")
            _reload()

        ui.run_bg(lambda: ui.run(["lp", "-d", name, test_file], timeout=10), done=_done)

    def _cancel_job(jid):
        if not _JOB_RE.match(jid or ""):
            return
        if not ui.confirm(
            app,
            "Cancelar impressão",
            f"Deseja cancelar o trabalho de impressão \"{jid}\"?",
            ok="Cancelar trabalho",
            danger=True,
        ):
            return

        def _done(res, err):
            if not ui.alive(box):
                return
            if err or res[0] != 0:
                ui.error(app, "Fila de impressão", "Não foi possível cancelar o trabalho selecionado.")
            _reload()

        ui.run_bg(lambda: ui.run(["cancel", jid], timeout=8), done=_done)

    def _on_loaded(res, err):
        if not ui.alive(box):
            return
        if err or not res:
            _set_box_content(
                content_box,
                [
                    ui.make_card(
                        "Não foi possível listar as impressoras",
                        "Verifique se o serviço de impressão está ativo e tente novamente.",
                        "printer",
                    )
                ],
            )
            return

        printers, default_name, jobs = res
        widgets = [ui.section("Impressoras instaladas")]

        if not printers:
            widgets.append(
                ui.make_card(
                    "Nenhuma impressora instalada",
                    "Clique em \"Adicionar impressora\" acima para configurar sua impressora.",
                    "printer",
                )
            )
        else:
            for p in printers:
                name = p["name"]
                is_def = name == default_name
                sub = p["status"] + (" • Padrão" if is_def else "")
                btns = Gtk.Box(spacing=6)
                if not is_def:
                    btns.pack_start(
                        ui.button("Definir padrão", lambda _b, n=name: _set_default(n)),
                        False, False, 0,
                    )
                btns.pack_start(
                    ui.button("Página de teste", lambda _b, n=name: _print_test(n)),
                    False, False, 0,
                )
                btns.pack_start(
                    ui.button(
                        "Ver fila",
                        lambda _b, n=name: (selected.__setitem__("printer", n), _reload()),
                    ),
                    False, False, 0,
                )
                widgets.append(
                    ui.make_card(name, sub, "printer", right_widget=btns)
                )

        # Fila de impressão
        filtered_jobs = jobs
        q_title = "Fila de impressão"
        if selected["printer"]:
            filtered_jobs = [j for j in jobs if j["printer"] == selected["printer"]]
            q_title = f"Fila de impressão — {selected['printer']}"

        q_hdr = Gtk.Box(spacing=8)
        q_hdr.pack_start(ui.section(q_title), True, True, 0)
        if selected["printer"]:
            q_hdr.pack_end(
                ui.button("Mostrar todas", lambda _b: (selected.__setitem__("printer", None), _reload())),
                False, False, 0,
            )
        q_hdr.pack_end(ui.button("Atualizar", lambda _b: _reload()), False, False, 0)
        widgets.append(q_hdr)

        if not filtered_jobs:
            widgets.append(
                ui.make_card(
                    "Nenhum trabalho na fila",
                    "Não há documentos aguardando impressão no momento.",
                    "document-print",
                )
            )
        else:
            for j in filtered_jobs:
                jid = j["id"]
                info = f"Impressora: {j['printer'] or '-'} • Usuário: {j['user']}"
                widgets.append(
                    ui.make_card(
                        f"Documento ({jid})",
                        info,
                        "document-print",
                        right_widget=ui.button(
                            "Cancelar",
                            lambda _b, job_id=jid: _cancel_job(job_id),
                            danger=True,
                        ),
                    )
                )

        _set_box_content(content_box, widgets)

    _reload()


# ==============================================================================
# DESCOBERTA DE DISPOSITIVOS DE PONTEIRO (MOUSE / TOUCHPAD)
# ==============================================================================

def _discover_pointers():
    """Retorna (mouses, touchpads) como listas de dicts {'id': str, 'name': str}."""
    rc, out, _ = ui.run(["xinput", "list", "--short"], timeout=5)
    mouses = []
    touchpads = []
    if rc != 0:
        return mouses, touchpads
    for line in out.splitlines():
        if "slave  pointer" not in line:
            continue
        m = re.search(r"↳\s+(.+?)\s+id=(\d+)", line)
        if not m:
            continue
        name = m.group(1).strip()
        dev_id = m.group(2).strip()
        low = name.lower()
        if "virtual core" in low or "xtest" in low or "keyboard" in low:
            continue
        if "touchpad" in low or "synaptics" in low or "trackpad" in low:
            touchpads.append({"id": dev_id, "name": name})
        else:
            mouses.append({"id": dev_id, "name": name})
    touchpad_prefixes = set()
    for tp in touchpads:
        tp_low = tp["name"].lower()
        prefix = re.sub(r"\s+(?:touchpad|trackpad)$", "", tp_low).strip()
        if prefix and prefix != tp_low:
            touchpad_prefixes.add(prefix)
    if touchpad_prefixes:
        mouses = [
            dev for dev in mouses
            if re.sub(r"\s+mouse$", "", dev["name"].lower()).strip() not in touchpad_prefixes
        ]
    return mouses, touchpads


def _xinput_list_props(dev_id):
    rc, out, _ = ui.run(["xinput", "list-props", str(dev_id)], timeout=4)
    props = {}
    if rc != 0:
        return props
    for line in out.splitlines():
        m = re.match(r"^\s+(.+?)\s+\(\d+\):\s*(.*)$", line)
        if m:
            props[m.group(1).strip()] = m.group(2).strip()
    return props


def _pointer_prop_path(dev_name, prop_name):
    san = _sanitize_xfconf_dev(dev_name)
    prop_san = _sanitize_xfconf_dev(prop_name)
    return f"/{san}/Properties/{prop_san}"


def _set_pointer_int_prop(dev, prop_name, value):
    ival = 1 if value else 0
    rc, _, _ = ui.run(["xinput", "set-prop", dev["id"], prop_name, str(ival)], timeout=4)
    if rc != 0:
        return False
    ui.xset("pointers", _pointer_prop_path(dev["name"], prop_name), "int", str(ival))
    return True


def _set_pointer_accel(dev, accel_float):
    val_str = f"{max(-1.0, min(1.0, float(accel_float))):.2f}"
    rc, _, _ = ui.run(["xinput", "set-prop", dev["id"], "libinput Accel Speed", val_str], timeout=4)
    x_ok = ui.xset("pointers", _pointer_prop_path(dev["name"], "libinput Accel Speed"), "double", val_str)
    return rc == 0 or bool(x_ok)


def _set_scroll_two_finger(dev, enabled):
    vals = ("1", "0", "0") if enabled else ("0", "1", "0")
    rc, _, _ = ui.run(
        ["xinput", "set-prop", dev["id"], "libinput Scroll Method Enabled", *vals],
        timeout=4,
    )
    prop = _pointer_prop_path(dev["name"], "libinput Scroll Method Enabled")
    rc_x, _, _ = ui.run(
        [
            "xfconf-query", "-c", "pointers", "-p", prop, "-n",
            "-t", "int", "-s", vals[0],
            "-t", "int", "-s", vals[1],
            "-t", "int", "-s", vals[2],
        ],
        timeout=4,
    )
    return rc == 0 or rc_x == 0


# ==============================================================================
# 3. MOUSE
# ==============================================================================

def build_mouse(app, box):
    container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    container.pack_start(ui.loading(), False, False, 0)
    box.pack_start(container, False, False, 0)

    def _load():
        mouses, _ = _discover_pointers()
        dev = mouses[0] if mouses else None
        props = _xinput_list_props(dev["id"]) if dev else {}
        dbl_time = _parse_int(ui.xget("xsettings", "/Net/DoubleClickTime", 400), 400)
        cursor_size = _parse_int(ui.xget("xsettings", "/Gtk/CursorThemeSize", 24), 24)
        right_handed = True
        nat_scroll = False
        accel_val = 0.0
        if dev:
            san = _sanitize_xfconf_dev(dev["name"])
            rh = ui.xget("pointers", f"/{san}/RightHanded", None)
            if rh is not None:
                right_handed = _parse_bool(rh, True)
            else:
                rc_m, map_out, _ = ui.run(["xinput", "get-button-map", dev["id"]], timeout=4)
                if rc_m == 0:
                    parts = map_out.split()
                    if len(parts) >= 3 and parts[0] == "3" and parts[2] == "1":
                        right_handed = False
            ns_raw = props.get("libinput Natural Scrolling Enabled")
            if ns_raw is not None:
                nat_scroll = ns_raw.strip().startswith("1")
            else:
                nat_scroll = _parse_bool(ui.xget("pointers", _pointer_prop_path(dev["name"], "libinput Natural Scrolling Enabled"), 0), False)
            ac_raw = props.get("libinput Accel Speed")
            if ac_raw is not None:
                accel_val = _parse_float(ac_raw.split()[0], 0.0)
            else:
                accel_val = _parse_float(ui.xget("pointers", _pointer_prop_path(dev["name"], "libinput Accel Speed"), 0.0), 0.0)
        return dev, right_handed, nat_scroll, accel_val, dbl_time, cursor_size

    def _on_loaded(res, err):
        if not ui.alive(box):
            return
        if err or not res:
            _set_box_content(container, [ui.make_card("Erro ao carregar configurações do mouse", "Tente abrir esta tela novamente.", "input-mouse")])
            return

        dev, right_handed, nat_scroll, accel_val, dbl_time, cursor_size = res
        widgets = [ui.section("Comportamento do mouse")]

        if dev:
            slider_val = max(0, min(20, int(round((accel_val + 1.0) * 10))))
            widgets.append(
                ui.slider_row(
                    "Velocidade do ponteiro",
                    f"Ajusta a sensibilidade do mouse ({dev['name']})",
                    "input-mouse",
                    slider_val,
                    0,
                    20,
                    1,
                    lambda v, d=dev: _set_pointer_accel(d, (v - 10) / 10.0),
                )
            )

            def _on_primary(choice):
                is_right = choice == "right"
                san = _sanitize_xfconf_dev(dev["name"])
                x_ok = ui.xset("pointers", f"/{san}/RightHanded", "bool", is_right)
                rc_m, map_out, _ = ui.run(["xinput", "get-button-map", dev["id"]], timeout=4)
                if rc_m == 0:
                    parts = map_out.split()
                    if len(parts) >= 3:
                        parts[0] = "1" if is_right else "3"
                        parts[2] = "3" if is_right else "1"
                        ui.run(["xinput", "set-button-map", dev["id"], *parts], timeout=4)
                return bool(x_ok) or rc_m == 0

            widgets.append(
                ui.combo_row(
                    "Botão principal",
                    "Escolha qual botão faz o clique principal",
                    "input-mouse",
                    [("right", "Esquerdo (padrão)"), ("left", "Direito (para canhotos)")],
                    "right" if right_handed else "left",
                    _on_primary,
                )
            )

            widgets.append(
                ui.switch_row(
                    "Rolagem natural",
                    "Inverte a direção de rolagem da rodinha do mouse",
                    "input-mouse",
                    nat_scroll,
                    lambda on, d=dev: _set_pointer_int_prop(d, "libinput Natural Scrolling Enabled", on),
                )
            )
        else:
            widgets.append(
                ui.make_card(
                    "Nenhum mouse externo detectado",
                    "As opções de clique duplo e tamanho do ponteiro abaixo continuam valendo para o cursor.",
                    "input-mouse",
                )
            )

        widgets.append(ui.section("Clique duplo e ponteiro"))
        widgets.append(
            ui.slider_row(
                "Velocidade do clique duplo",
                "Intervalo máximo em milissegundos entre os dois cliques",
                "input-mouse",
                max(200, min(1000, dbl_time)),
                200,
                1000,
                50,
                lambda v: bool(ui.xset("xsettings", "/Net/DoubleClickTime", "int", str(int(v)))),
            )
        )

        size_opts = [
            ("16", "Pequeno (16)"),
            ("24", "Padrão (24)"),
            ("32", "Grande (32)"),
            ("40", "Muito grande (40)"),
            ("48", "Extra grande (48)"),
        ]
        closest = min((16, 24, 32, 40, 48), key=lambda s: abs(s - cursor_size))
        widgets.append(
            ui.combo_row(
                "Tamanho do ponteiro",
                "Aumente a seta do mouse para facilitar a leitura",
                "preferences-desktop-cursors",
                size_opts,
                str(closest),
                lambda s: bool(ui.xset("xsettings", "/Gtk/CursorThemeSize", "int", str(int(s)))),
            )
        )

        _set_box_content(container, widgets)

    ui.run_bg(_load, done=_on_loaded)


# ==============================================================================
# 4. TOUCHPAD
# ==============================================================================

def build_touchpad(app, box):
    pending = {"timer_id": None, "dialog": None, "done": True, "dev": None}

    def _cleanup_timer_and_dialog():
        if pending["timer_id"] is not None:
            try:
                GLib.source_remove(pending["timer_id"])
            except Exception:
                pass
            pending["timer_id"] = None
        if pending["dialog"] is not None:
            try:
                pending["dialog"].destroy()
            except Exception:
                pass
            pending["dialog"] = None

    def _on_destroy(_w):
        was_pending = not pending["done"] and pending["dev"] is not None
        dev_to_restore = pending["dev"]
        pending["done"] = True
        pending["dev"] = None
        _cleanup_timer_and_dialog()
        if was_pending:
            _set_pointer_int_prop(dev_to_restore, "Device Enabled", True)

    box.connect("destroy", _on_destroy)

    container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    container.pack_start(ui.loading(), False, False, 0)
    box.pack_start(container, False, False, 0)

    def _revert_touchpad(dev, reload_page=True):
        if pending["done"]:
            return
        pending["done"] = True
        pending["dev"] = None
        _cleanup_timer_and_dialog()
        ui.run_bg(
            lambda: _set_pointer_int_prop(dev, "Device Enabled", True),
            done=(lambda _r, _e: app.reload_page() if reload_page and ui.alive(box) else None),
        )

    def _prompt_confirm_disable(dev):
        if not ui.alive(box):
            ui.run_bg(lambda: _set_pointer_int_prop(dev, "Device Enabled", True))
            return False
        _cleanup_timer_and_dialog()
        remaining = {"s": 15}
        pending["done"] = False
        pending["dev"] = dev

        parent = app if isinstance(app, Gtk.Window) else None
        dlg = Gtk.MessageDialog(
            transient_for=parent,
            modal=True,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.NONE,
            text="Manter o touchpad desligado?",
        )
        dlg.format_secondary_text(
            f"O touchpad foi desligado. Confirme em {remaining['s']} segundos ou ele será ligado novamente automaticamente."
        )
        dlg.add_button("Ligar novamente", Gtk.ResponseType.CANCEL)
        btn_ok = dlg.add_button("Manter desligado", Gtk.ResponseType.OK)
        btn_ok.get_style_context().add_class("suggested-action")
        pending["dialog"] = dlg

        def _on_response(_d, resp):
            if resp == Gtk.ResponseType.OK:
                if not pending["done"]:
                    pending["done"] = True
                    pending["dev"] = None
                    _cleanup_timer_and_dialog()
            else:
                _revert_touchpad(dev, reload_page=True)

        def _tick():
            if pending["done"]:
                pending["timer_id"] = None
                return False
            if not ui.alive(box):
                _revert_touchpad(dev, reload_page=False)
                return False
            remaining["s"] -= 1
            if remaining["s"] <= 0:
                _revert_touchpad(dev, reload_page=True)
                return False
            dlg.format_secondary_text(
                f"O touchpad foi desligado. Confirme em {remaining['s']} segundos ou ele será ligado novamente automaticamente."
            )
            return True

        dlg.connect("response", _on_response)
        pending["timer_id"] = GLib.timeout_add_seconds(1, _tick)
        dlg.show_all()
        return False

    def _load():
        _, touchpads = _discover_pointers()
        dev = touchpads[0] if touchpads else None
        if not dev:
            return None
        props = _xinput_list_props(dev["id"])

        def _read_bool(prop_name, default=False):
            raw = props.get(prop_name)
            if raw is not None:
                return raw.strip().split(",")[0].strip() == "1"
            return _parse_bool(ui.xget("pointers", _pointer_prop_path(dev["name"], prop_name), 1 if default else 0), default)

        scroll_raw = props.get("libinput Scroll Method Enabled", "")
        two_finger = True
        if scroll_raw:
            parts = [p.strip() for p in scroll_raw.split(",")]
            if parts:
                two_finger = parts[0] == "1"

        accel_raw = props.get("libinput Accel Speed")
        if accel_raw is not None:
            accel = _parse_float(accel_raw.split()[0], 0.0)
        else:
            accel = _parse_float(ui.xget("pointers", _pointer_prop_path(dev["name"], "libinput Accel Speed"), 0.0), 0.0)

        return {
            "dev": dev,
            "enabled": _read_bool("Device Enabled", True),
            "tapping": _read_bool("libinput Tapping Enabled", True),
            "two_finger": two_finger,
            "nat_scroll": _read_bool("libinput Natural Scrolling Enabled", False),
            "dwt": _read_bool("libinput Disable While Typing Enabled", True),
            "accel": accel,
            "has_tapping": "libinput Tapping Enabled" in props,
            "has_scroll": "libinput Scroll Method Enabled" in props,
            "has_nat": "libinput Natural Scrolling Enabled" in props,
            "has_dwt": "libinput Disable While Typing Enabled" in props,
            "has_accel": "libinput Accel Speed" in props,
        }

    def _on_loaded(res, err):
        if not ui.alive(box):
            return
        if err or not res:
            _set_box_content(
                container,
                [
                    ui.make_card(
                        "Nenhum touchpad encontrado",
                        "Este computador não parece ter um touchpad conectado no momento.",
                        "input-touchpad",
                    )
                ],
            )
            return

        dev = res["dev"]

        def _toggle_touchpad(on):
            if on:
                return _set_pointer_int_prop(dev, "Device Enabled", True)
            mouses, _ = _discover_pointers()
            if not mouses:
                raise RuntimeError(
                    "Nenhum mouse externo foi detectado. Conecte um mouse antes de desligar o touchpad para não ficar sem como mover o ponteiro."
                )
            ok = _set_pointer_int_prop(dev, "Device Enabled", False)
            if not ok:
                return False
            GLib.idle_add(_prompt_confirm_disable, dev)
            return True

        widgets = [
            ui.section(f"Touchpad ({dev['name']})"),
            ui.switch_row(
                "Touchpad",
                "Ligar ou desligar o touchpad do notebook",
                "input-touchpad",
                res["enabled"],
                _toggle_touchpad,
            ),
        ]

        if res["has_tapping"]:
            widgets.append(
                ui.switch_row(
                    "Toque para clicar",
                    "Dê um toque leve no touchpad em vez de pressionar o botão",
                    "input-touchpad",
                    res["tapping"],
                    lambda on: _set_pointer_int_prop(dev, "libinput Tapping Enabled", on),
                )
            )
        if res["has_scroll"]:
            widgets.append(
                ui.switch_row(
                    "Rolagem com dois dedos",
                    "Deslize dois dedos para rolar páginas para cima ou para baixo",
                    "input-touchpad",
                    res["two_finger"],
                    lambda on: _set_scroll_two_finger(dev, on),
                )
            )
        if res["has_nat"]:
            widgets.append(
                ui.switch_row(
                    "Rolagem natural",
                    "Move o conteúdo na mesma direção dos dedos, como em um celular",
                    "input-touchpad",
                    res["nat_scroll"],
                    lambda on: _set_pointer_int_prop(dev, "libinput Natural Scrolling Enabled", on),
                )
            )
        if res["has_dwt"]:
            widgets.append(
                ui.switch_row(
                    "Desativar enquanto digita",
                    "Evita toques acidentais com a palma da mão ao digitar",
                    "input-keyboard",
                    res["dwt"],
                    lambda on: _set_pointer_int_prop(dev, "libinput Disable While Typing Enabled", on),
                )
            )
        if res["has_accel"]:
            slider_val = max(0, min(20, int(round((res["accel"] + 1.0) * 10))))
            widgets.append(
                ui.slider_row(
                    "Velocidade do cursor",
                    "Ajusta a sensibilidade do touchpad",
                    "input-touchpad",
                    slider_val,
                    0,
                    20,
                    1,
                    lambda v: _set_pointer_accel(dev, (v - 10) / 10.0),
                )
            )

        _set_box_content(container, widgets)

    ui.run_bg(_load, done=_on_loaded)


# ==============================================================================
# 5. TECLADO
# ==============================================================================

_LAYOUT_OPTIONS = [
    ("br:", "Português (Brasil ABNT2)"),
    ("us:intl", "Inglês (EUA, internacional com acentos)"),
    ("us:", "Inglês (EUA, padrão)"),
    ("pt:", "Português (Portugal)"),
    ("es:", "Espanhol"),
]


def _apply_layout(layout_id):
    if ":" not in (layout_id or ""):
        return False
    layout, variant = layout_id.split(":", 1)
    if not re.match(r"^[a-z]{2,3}$", layout):
        return False
    if variant and not re.match(r"^[a-zA-Z0-9_-]+$", variant):
        return False

    ui.xset("keyboard-layout", "/Default/XkbDisable", "bool", False)
    ok1 = ui.xset("keyboard-layout", "/Default/XkbLayout", "string", layout)
    ok2 = ui.xset("keyboard-layout", "/Default/XkbVariant", "string", variant)

    cmd = ["setxkbmap", "-layout", layout, "-variant", variant]
    rc, _, _ = ui.run(cmd, timeout=5)
    return bool(ok1 and ok2) or rc == 0


def build_teclado(app, box):
    container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    container.pack_start(ui.loading(), False, False, 0)
    box.pack_start(container, False, False, 0)

    def _load():
        layout = str(ui.xget("keyboard-layout", "/Default/XkbLayout", "br") or "br").strip().split(",")[0]
        variant = str(ui.xget("keyboard-layout", "/Default/XkbVariant", "") or "").strip().split(",")[0]
        repeat = _parse_bool(ui.xget("keyboards", "/Default/KeyRepeat", True), True)
        delay = _parse_int(ui.xget("keyboards", "/Default/KeyRepeat/Delay", 500), 500)
        rate = _parse_int(ui.xget("keyboards", "/Default/KeyRepeat/Rate", 20), 20)
        numlock = _parse_bool(ui.xget("keyboards", "/Default/RestoreNumlock", False), False)
        return f"{layout}:{variant}", repeat, delay, rate, numlock

    def _on_loaded(res, err):
        if not ui.alive(box):
            return
        if err or not res:
            _set_box_content(container, [ui.make_card("Erro ao carregar teclado", "Tente abrir esta tela novamente.", "input-keyboard")])
            return

        active_id, repeat, delay, rate, numlock = res
        known_ids = {opt[0] for opt in _LAYOUT_OPTIONS}
        options = list(_LAYOUT_OPTIONS)
        if active_id not in known_ids:
            options.append((active_id, f"Atual ({active_id.rstrip(':')})"))

        widgets = [
            ui.section("Idioma e comportamento"),
            ui.combo_row(
                "Layout do teclado",
                "Escolha o modelo físico do seu teclado para que acentos e o \"ç\" funcionem corretamente",
                "input-keyboard",
                options,
                active_id,
                _apply_layout,
            ),
            ui.switch_row(
                "Repetição de teclas",
                "Repete a letra automaticamente enquanto você mantém uma tecla pressionada",
                "input-keyboard",
                repeat,
                lambda on: bool(ui.xset("keyboards", "/Default/KeyRepeat", "bool", bool(on))),
            ),
            ui.slider_row(
                "Atraso para repetir",
                "Tempo de espera (ms) antes da tecla começar a repetir",
                "input-keyboard",
                max(150, min(1000, delay)),
                150,
                1000,
                50,
                lambda v: bool(ui.xset("keyboards", "/Default/KeyRepeat/Delay", "int", str(int(v)))),
            ),
            ui.slider_row(
                "Velocidade de repetição",
                "Quantas vezes por segundo a tecla se repete",
                "input-keyboard",
                max(5, min(60, rate)),
                5,
                60,
                1,
                lambda v: bool(ui.xset("keyboards", "/Default/KeyRepeat/Rate", "int", str(int(v)))),
            ),
            ui.switch_row(
                "Num Lock ao iniciar",
                "Lembra o estado do teclado numérico ao entrar no sistema",
                "input-keyboard",
                numlock,
                lambda on: bool(ui.xset("keyboards", "/Default/RestoreNumlock", "bool", bool(on))),
            ),
            ui.section("Atalhos úteis do sistema"),
        ]

        shortcuts = [
            ("Win (tecla do Windows)", "Abre o menu Iniciar"),
            ("Win + E", "Abre o Explorador de Arquivos"),
            ("Win + D", "Minimiza ou restaura todas as janelas para ver a área de trabalho"),
            ("Win + L", "Bloqueia a tela"),
            ("Alt + Tab", "Alterna entre os programas abertos"),
            ("Ctrl + Shift + Esc", "Abre o Gerenciador de Tarefas"),
            ("Print Screen", "Tira uma captura da tela"),
            ("Ctrl + C / Ctrl + V", "Copia e cola texto ou arquivos"),
        ]
        for key, desc in shortcuts:
            widgets.append(ui.make_card(key, desc, "input-keyboard"))

        _set_box_content(container, widgets)

    ui.run_bg(_load, done=_on_loaded)


# ==============================================================================
# 6. USB E UNIDADES REMOVÍVEIS
# ==============================================================================

def _get_usb_and_drives():
    usb_devices = []
    rc_u, out_u, _ = ui.run(["lsusb"], timeout=5)
    if rc_u == 0:
        for line in out_u.splitlines():
            m = re.search(r"ID\s+[0-9a-fA-F:]+\s+(.*)$", line)
            if m:
                name = m.group(1).strip()
                if "root hub" not in name.lower():
                    usb_devices.append(name)

    drives = []
    rc_b, out_b, _ = ui.run(
        ["lsblk", "-J", "-o", "NAME,LABEL,SIZE,MODEL,RM,TRAN,MOUNTPOINT,TYPE,FSTYPE"],
        timeout=5,
    )
    if rc_b == 0 and out_b:
        try:
            data = json.loads(out_b)
        except ValueError:
            data = {}

        def _walk(nodes, parent_name=None, parent_rm=False, parent_tran=""):
            for n in nodes or []:
                name = n.get("name", "")
                typ = n.get("type", "")
                rm = bool(n.get("rm")) or parent_rm
                tran = (n.get("tran") or parent_tran or "").lower()
                is_removable = rm or tran == "usb"
                children = n.get("children") or []
                if typ == "part" and is_removable and n.get("fstype"):
                    drives.append(
                        {
                            "name": name,
                            "parent": parent_name or name,
                            "label": n.get("label") or n.get("model") or f"Unidade ({name})",
                            "size": n.get("size") or "",
                            "mount": n.get("mountpoint") or "",
                        }
                    )
                elif typ == "disk" and is_removable and not children and n.get("fstype"):
                    drives.append(
                        {
                            "name": name,
                            "parent": name,
                            "label": n.get("label") or n.get("model") or f"Unidade ({name})",
                            "size": n.get("size") or "",
                            "mount": n.get("mountpoint") or "",
                        }
                    )
                if children:
                    _walk(children, parent_name=name if typ == "disk" else parent_name, parent_rm=rm, parent_tran=tran)

        _walk(data.get("blockdevices"))

    automount = _parse_bool(ui.xget("thunar-volman", "/automount-drives/enabled", True), True)
    autobrowse = _parse_bool(ui.xget("thunar-volman", "/autobrowse/enabled", False), False)
    automedia = _parse_bool(ui.xget("thunar-volman", "/automount-media/enabled", True), True)
    return usb_devices, drives, automount, autobrowse, automedia


def build_usb(app, box):
    container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    container.pack_start(ui.loading(), False, False, 0)
    box.pack_start(container, False, False, 0)

    def _reload():
        if not ui.alive(box):
            return
        ui.run_bg(_get_usb_and_drives, done=_on_loaded)

    def _open_drive(drv):
        name = drv["name"]
        if not _BLK_NAME_RE.match(name):
            return
        if drv["mount"]:
            _launch_app(app, [os.path.expanduser("~/.local/bin/win11-explorer"), drv["mount"]], "o Explorador de Arquivos")
            return

        def _mount_work():
            rc, out, err = ui.run(["udisksctl", "mount", "-b", f"/dev/{name}"], timeout=12)
            if rc != 0:
                return False, err or out
            m = re.search(r"at\s+(/[^\n]+)", out)
            return True, m.group(1).strip().removesuffix(".") if m else ""

        def _mount_done(res, err):
            if not ui.alive(box):
                return
            if err or not res or not res[0]:
                ui.error(app, "Abrir unidade", f"Não foi possível abrir \"{drv['label']}\".")
                return
            if res[1]:
                _launch_app(app, [os.path.expanduser("~/.local/bin/win11-explorer"), res[1]], "o Explorador de Arquivos")
            _reload()

        ui.run_bg(_mount_work, done=_mount_done)

    def _eject_drive(drv):
        name = drv["name"]
        parent = drv["parent"]
        if not _BLK_NAME_RE.match(name) or not _BLK_NAME_RE.match(parent):
            return
        if not ui.confirm(
            app,
            "Ejetar unidade",
            f"Deseja remover \"{drv['label']}\" com segurança? Feche antes qualquer arquivo aberto dessa unidade.",
            ok="Ejetar",
            danger=False,
        ):
            return

        def _eject_work():
            if drv["mount"]:
                rc_u, _o, err = ui.run(["udisksctl", "unmount", "-b", f"/dev/{name}"], timeout=12)
                if rc_u != 0:
                    return False, False, err or "A unidade parece estar em uso."
            rc_p, _o_p, _err_p = ui.run(["udisksctl", "power-off", "-b", f"/dev/{parent}"], timeout=10)
            return True, rc_p == 0, ""

        def _eject_done(res, err):
            if not ui.alive(box):
                return
            if err or not res or not res[0]:
                ui.error(
                    app,
                    "Ejetar unidade",
                    "Não foi possível ejetar agora. Feche arquivos ou janelas abertas dessa unidade e tente novamente.",
                )
                return
            if res[1]:
                ui.info(app, "Ejetar unidade", f"\"{drv['label']}\" já pode ser desconectado com segurança.")
            else:
                ui.info(
                    app,
                    "Ejetar unidade",
                    f"\"{drv['label']}\" foi desmontado, mas não foi possível desligar a energia do dispositivo. Verifique se não está em uso antes de remover.",
                )
            _reload()

        ui.run_bg(_eject_work, done=_eject_done)

    def _on_loaded(res, err):
        if not ui.alive(box):
            return
        if err or not res:
            _set_box_content(container, [ui.make_card("Erro ao verificar dispositivos USB", "Tente abrir esta tela novamente.", "drive-removable-media")])
            return

        usb_devices, drives, automount, autobrowse, automedia = res
        widgets = [
            ui.section("Comportamento ao conectar"),
            ui.switch_row(
                "Montar pendrives e HDs externos automaticamente",
                "Prepara a unidade para uso assim que for conectada",
                "drive-removable-media",
                automount,
                lambda on: bool(ui.xset("thunar-volman", "/automount-drives/enabled", "bool", bool(on))),
            ),
            ui.switch_row(
                "Abrir pasta automaticamente ao conectar",
                "Abre o Explorador de Arquivos quando um pendrive for inserido",
                "folder",
                autobrowse,
                lambda on: bool(ui.xset("thunar-volman", "/autobrowse/enabled", "bool", bool(on))),
            ),
            ui.switch_row(
                "Montar CDs e DVDs automaticamente",
                "Prepara discos ópticos assim que forem inseridos",
                "media-optical",
                automedia,
                lambda on: bool(ui.xset("thunar-volman", "/automount-media/enabled", "bool", bool(on))),
            ),
        ]

        drv_hdr = Gtk.Box(spacing=8)
        drv_hdr.pack_start(ui.section("Unidades removíveis"), True, True, 0)
        drv_hdr.pack_end(ui.button("Atualizar", lambda _b: _reload()), False, False, 0)
        widgets.append(drv_hdr)

        if not drives:
            widgets.append(
                ui.make_card(
                    "Nenhuma unidade removível conectada",
                    "Conecte um pendrive ou HD externo para vê-lo aqui.",
                    "drive-removable-media",
                )
            )
        else:
            for drv in drives:
                sub_parts = [drv["size"]] if drv["size"] else []
                sub_parts.append("Pronta para abrir" if drv["mount"] else "Desconectada")
                btns = Gtk.Box(spacing=6)
                btns.pack_start(
                    ui.button("Abrir", lambda _b, d=drv: _open_drive(d), primary=True),
                    False, False, 0,
                )
                btns.pack_start(
                    ui.button("Ejetar", lambda _b, d=drv: _eject_drive(d)),
                    False, False, 0,
                )
                widgets.append(
                    ui.make_card(
                        drv["label"],
                        " • ".join(sub_parts),
                        "drive-removable-media",
                        right_widget=btns,
                    )
                )

        widgets.append(ui.section("Outros dispositivos USB conectados"))
        if not usb_devices:
            widgets.append(
                ui.make_card(
                    "Nenhum dispositivo USB adicional encontrado",
                    "Dispositivos conectados às portas USB aparecerão aqui.",
                    "computer",
                )
            )
        else:
            for dev_name in usb_devices:
                widgets.append(ui.make_card(dev_name, "Conectado via USB", "computer"))

        _set_box_content(container, widgets)

    _reload()


# ==============================================================================
# REGISTRO DE PÁGINAS
# ==============================================================================

PAGES = {
    "bluetooth": (
        "Bluetooth",
        "Gerencie fones, caixas de som, celulares e outros dispositivos sem fio",
        build_bluetooth,
    ),
    "impressoras": (
        "Impressoras e scanners",
        "Escolha a impressora padrão, veja a fila e imprima páginas de teste",
        build_impressoras,
    ),
    "mouse": (
        "Mouse",
        "Velocidade, botão principal, rolagem natural, clique duplo e tamanho do ponteiro",
        build_mouse,
    ),
    "touchpad": (
        "Touchpad",
        "Toques, rolagem com dois dedos e sensibilidade do touchpad",
        build_touchpad,
    ),
    "teclado": (
        "Teclado",
        "Idioma do teclado, repetição de teclas, Num Lock e atalhos úteis",
        build_teclado,
    ),
    "usb": (
        "USB e unidades removíveis",
        "Pendrives, discos externos e abertura automática ao conectar",
        build_usb,
    ),
}
