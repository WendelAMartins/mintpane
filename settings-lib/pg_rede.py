#!/usr/bin/env python3
"""
Tela "Rede e internet" do app Configurações (estilo visual Windows 11, GTK 3).
Todas as operações de rede usam nmcli em modo terse (-t) com escape de ':'.
Senhas nunca são passadas na linha de comando: usa-se arquivo temporário 0600
removido imediatamente após o uso.
"""
import ipaddress
import os
import socket
import subprocess
import sys
import tempfile
import urllib.request

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango

import ui


# ---------------------------------------------------------------------------
# Utilitários de execução e parsing terse do nmcli
# ---------------------------------------------------------------------------

def _split_terse(line):
    """Divide uma linha do nmcli -t respeitando escapes \\: e \\\\."""
    parts = []
    buf = []
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if ch == "\\" and i + 1 < n:
            nxt = line[i + 1]
            if nxt in (":", "\\"):
                buf.append(nxt)
                i += 2
                continue
        if ch == ":":
            parts.append("".join(buf))
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    parts.append("".join(buf))
    return parts


def _nmcli(args, timeout=12, input_text=None):
    return ui.run(["env", "LC_ALL=C", "nmcli", *args], timeout=timeout, input_text=input_text)


def _create_passwd_file(entries):
    """
    Cria um arquivo temporário com permissão 0600 de forma atômica.
    entries: dict {chave_nm: valor_senha}
    Retorna o caminho do arquivo. O chamador DEVE removê-lo em finally.
    """
    fd, path = tempfile.mkstemp(prefix="win11-nm-", suffix=".pw")
    try:
        os.chmod(path, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            for key, value in entries.items():
                clean_val = str(value).replace("\r", "").replace("\n", "")
                f.write(f"{key}:{clean_val}\n")
        return path
    except Exception:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise


def _remove_file_safe(path):
    if not path:
        return
    try:
        os.unlink(path)
    except OSError:
        pass


def _write_marker_atomic(path, value):
    tmp = f"{path}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as mf:
            mf.write(value)
        os.replace(tmp, path)
    except OSError:
        _remove_file_safe(tmp)
        try:
            with open(path, "w", encoding="utf-8") as mf:
                mf.write(value)
        except OSError:
            pass


def _read_wifi_secret(uuid, pw_key, timeout=12):
    """
    Lê a senha do perfil com subprocess direto para preservar espaços no
    início/fim, removendo apenas a quebra de linha final. Nunca registra a senha.
    Retorna (rc: int, secret: str).
    """
    try:
        proc = subprocess.run(
            ["env", "LC_ALL=C", "nmcli", "-s", "-g", pw_key, "-e", "no", "connection", "show", "uuid", uuid],
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
        )
        return proc.returncode, (proc.stdout or "").rstrip("\r\n")
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""


def _set_wifi_secret(uuid, pw_key, password, friendly_err):
    """
    Grava a senha no perfil via stdin (sem expor no ps) e confirma relendo
    com '-s -g <pw_key> -e no'. Nunca registra ou retorna a senha.
    Retorna (ok: bool, err_msg: str).
    """
    clean_pw = str(password).replace("\r", "").replace("\n", "")
    edit_script = f"set {pw_key} {clean_pw}\nsave persistent\nquit\n"
    rc_pw, _o_pw, err_pw = _nmcli(["connection", "edit", "uuid", uuid], timeout=15, input_text=edit_script)
    if rc_pw != 0:
        if clean_pw and clean_pw in (err_pw or ""):
            return False, friendly_err
        return False, _friendly_nm_error(err_pw, friendly_err)
    rc_chk, saved_pw = _read_wifi_secret(uuid, pw_key, timeout=12)
    if rc_chk != 0 or saved_pw != clean_pw:
        return False, friendly_err
    return True, ""


def _friendly_nm_error(err, default="Não foi possível concluir a operação de rede."):
    msg = (err or "").strip()
    low = msg.lower()
    if any(k in low for k in (
        "secrets were required",
        "no secrets",
        "password",
        "psk",
        "authentication",
        "bad password",
        "incorrect",
        "wrong",
    )):
        return "A senha informada está incorreta ou foi recusada pela rede. Verifique e tente novamente."
    if "not found" in low or "no network with ssid" in low:
        return "A rede não foi encontrada no alcance. Atualize a lista e tente novamente."
    if "timeout" in low or "timed out" in low or "tempo esgotado" in low:
        return "O roteador demorou demais para responder. Tente novamente."
    if "wifi is disabled" in low or "wireless is disabled" in low:
        return "O Wi-Fi está desligado. Ative o Wi-Fi antes de continuar."
    if "no suitable device" in low or "unavailable" in low:
        return "Nenhum adaptador de rede disponível para essa ação."
    if "already exists" in low:
        return "Já existe uma configuração com esse nome."
    if "insufficient privileges" in low or "not authorized" in low:
        return "Permissão negada para alterar esta configuração de rede."
    if "connection activation failed" in low:
        return "Não foi possível conectar à rede. Confira a senha e se o sinal está bom."
    return msg if msg and len(msg) < 240 else default


def _is_password_error(err):
    low = (err or "").lower()
    return any(k in low for k in (
        "secrets were required",
        "no secrets",
        "password",
        "psk",
        "authentication",
        "incorrect",
        "wrong",
        "802-11-wireless-security",
    ))


def _clear_box(box):
    for child in box.get_children():
        box.remove(child)


def _signal_icon(signal):
    if signal >= 75:
        return "network-wireless-signal-excellent-symbolic"
    if signal >= 50:
        return "network-wireless-signal-good-symbolic"
    if signal >= 25:
        return "network-wireless-signal-ok-symbolic"
    return "network-wireless-signal-weak-symbolic"


def _signal_label(signal):
    if signal >= 75:
        return "Excelente"
    if signal >= 50:
        return "Bom"
    if signal >= 25:
        return "Razoável"
    return "Fraco"


def _prefix_to_netmask(prefix_str):
    try:
        prefix = int(prefix_str)
        if 0 <= prefix <= 32:
            return str(ipaddress.IPv4Network(f"0.0.0.0/{prefix}", strict=False).netmask)
    except (ValueError, TypeError):
        pass
    return ""


def _netmask_to_prefix(mask_str):
    s = (mask_str or "").strip()
    if s.isdigit():
        p = int(s)
        if 0 <= p <= 32:
            return p
        raise ValueError("A máscara numérica deve estar entre 0 e 32.")
    net = ipaddress.IPv4Network(f"0.0.0.0/{s}", strict=False)
    return net.prefixlen


def _make_back_row(app, target_page="wifi", label="← Voltar para Wi-Fi"):
    hb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    btn = ui.button(label, lambda *_: app.open_subpage("pg_rede", target_page))
    hb.pack_start(btn, False, False, 0)
    return hb


def _make_info_row(title, value, icon_name=None):
    lbl = Gtk.Label(label=value or "Não disponível", xalign=1)
    lbl.set_selectable(True)
    lbl.set_ellipsize(Pango.EllipsizeMode.END)
    lbl.set_max_width_chars(38)
    return ui.make_card(title, "", icon_name, right_widget=lbl)


def _get_saved_wifi_connections():
    """Retorna lista de dicts de conexões Wi-Fi salvas (exclui perfis mode=ap)."""
    rc, out, _ = _nmcli(["-t", "-f", "NAME,UUID,TYPE,AUTOCONNECT", "connection", "show"])
    items = []
    if rc != 0:
        return items
    for line in out.splitlines():
        parts = _split_terse(line)
        if len(parts) >= 4 and parts[2] == "802-11-wireless":
            rc_m, mode, _ = _nmcli(["-e", "no", "-g", "802-11-wireless.mode", "connection", "show", "uuid", parts[1]])
            if rc_m == 0 and mode.strip().lower() == "ap":
                continue
            items.append({
                "name": parts[0],
                "uuid": parts[1],
                "type": parts[2],
                "autoconnect": parts[3].lower() in ("yes", "sim"),
            })
    return items


def _get_connection_ssid(uuid):
    rc, out, _ = _nmcli(["-e", "no", "-g", "802-11-wireless.ssid", "connection", "show", "uuid", uuid])
    if rc == 0 and out:
        return out.strip()
    return ""


def _find_saved_wifi_for_ssid(ssid):
    for c in _get_saved_wifi_connections():
        if _get_connection_ssid(c["uuid"]) == ssid or c["name"] == ssid:
            return c
    return None


def _get_active_connections():
    """Retorna conexões ativas (exclui loopback)."""
    rc, out, _ = _nmcli(["-t", "-f", "NAME,UUID,TYPE,DEVICE", "connection", "show", "--active"])
    items = []
    if rc != 0:
        return items
    for line in out.splitlines():
        parts = _split_terse(line)
        if len(parts) >= 4:
            if parts[2] == "loopback" or parts[3] == "lo":
                continue
            items.append({
                "name": parts[0],
                "uuid": parts[1],
                "type": parts[2],
                "device": parts[3],
            })
    return items


def _get_device_details(device):
    """Coleta IPv4, máscara, gateway, DNS, MAC e velocidade de um dispositivo."""
    info = {
        "device": device,
        "type": "",
        "state": "",
        "connection": "",
        "ipv4": "",
        "prefix": "",
        "netmask": "",
        "gateway": "",
        "dns": [],
        "mac": "",
        "speed": "",
    }
    if not device:
        return info
    rc, out, _ = _nmcli(["-t", "device", "show", device])
    if rc != 0:
        return info
    for line in out.splitlines():
        parts = _split_terse(line)
        if len(parts) < 2:
            continue
        key = parts[0].strip()
        val = ":".join(parts[1:]).strip()
        if not val or val == "--":
            continue
        if key == "GENERAL.TYPE":
            info["type"] = val
        elif key == "GENERAL.STATE":
            info["state"] = val
        elif key == "GENERAL.CONNECTION":
            info["connection"] = val
        elif key == "GENERAL.HWADDR":
            info["mac"] = val
        elif key.startswith("IP4.ADDRESS[") and not info["ipv4"]:
            if "/" in val:
                addr, pref = val.split("/", 1)
                info["ipv4"] = addr
                info["prefix"] = pref
                info["netmask"] = _prefix_to_netmask(pref)
            else:
                info["ipv4"] = val
        elif key == "IP4.GATEWAY":
            info["gateway"] = val
        elif key.startswith("IP4.DNS["):
            info["dns"].append(val)
        elif key in ("WIFI.RATE", "CAPABILITIES.SPEED") and not info["speed"]:
            info["speed"] = val

    # Velocidade para Ethernet via sysfs se não vier pelo nmcli
    if not info["speed"] and info["type"] == "ethernet":
        speed_path = f"/sys/class/net/{device}/speed"
        try:
            with open(speed_path, "r", encoding="utf-8") as f:
                raw = f.read().strip()
            if raw.isdigit() and int(raw) > 0:
                info["speed"] = f"{raw} Mb/s"
        except OSError:
            pass

    # Velocidade do Wi-Fi via lista ativa se necessário
    if not info["speed"] and info["type"] == "wifi":
        rc2, out2, _ = _nmcli(["-t", "-f", "IN-USE,RATE", "device", "wifi", "list", "ifname", device])
        if rc2 == 0:
            for line in out2.splitlines():
                p = _split_terse(line)
                if len(p) >= 2 and p[0] == "*" and p[1]:
                    info["speed"] = p[1]
                    break
    return info


def _get_first_wifi_device():
    rc, out, _ = _nmcli(["-t", "-f", "DEVICE,TYPE,STATE", "device"])
    if rc != 0:
        return ""
    for line in out.splitlines():
        parts = _split_terse(line)
        if len(parts) >= 3 and parts[1] == "wifi":
            return parts[0]
    return ""


def _get_wifi_radio():
    rc, out, _ = _nmcli(["radio", "wifi"])
    if rc != 0:
        return False
    return out.strip().lower() in ("enabled", "ativado")


def _connect_wifi_network(ssid, password="", hidden=False, autoconnect=True, security=""):
    """
    Conecta a uma rede Wi-Fi sem expor a senha na linha de comando.
    Usa passwd-file 0600 removido em finally.
    Retorna (ok: bool, err_msg: str, is_pw_error: bool).
    """
    existing = _find_saved_wifi_for_ssid(ssid)
    pw_file = None
    created_uuid = None
    old_secret = None
    try:
        if existing and not password:
            rc, _o, err = _nmcli(["-w", "25", "connection", "up", "uuid", existing["uuid"]], timeout=35)
            if rc == 0:
                _nmcli(["connection", "modify", "uuid", existing["uuid"], "connection.autoconnect", "yes" if autoconnect else "no"])
                return True, "", False
            return False, _friendly_nm_error(err), _is_password_error(err)

        sec_up = (security or "").upper()
        is_wep = "WEP" in sec_up and "WPA" not in sec_up
        is_sae_only = "WPA3" in sec_up and "WPA2" not in sec_up and "WPA1" not in sec_up

        if not password and not sec_up:
            # Rede aberta
            args = ["-w", "25", "device", "wifi", "connect", ssid]
            if hidden:
                args.extend(["hidden", "yes"])
            rc, _o, err = _nmcli(args, timeout=35)
            if rc == 0:
                saved = _find_saved_wifi_for_ssid(ssid)
                if saved:
                    _nmcli(["connection", "modify", "uuid", saved["uuid"], "connection.autoconnect", "yes" if autoconnect else "no"])
                return True, "", False
            return False, _friendly_nm_error(err), _is_password_error(err)

        # Com senha: usa passwd-file 0600
        pw_key = "802-11-wireless-security.wep-key0" if is_wep else "802-11-wireless-security.psk"
        pw_file = _create_passwd_file({pw_key: password})

        if existing:
            target_uuid = existing["uuid"]
            rc_old, prev_pw = _read_wifi_secret(target_uuid, pw_key, timeout=12)
            if rc_old == 0 and prev_pw:
                old_secret = prev_pw
        else:
            iface = _get_first_wifi_device() or "*"
            key_mgmt = "none" if is_wep else ("sae" if is_sae_only else "wpa-psk")
            add_args = [
                "connection", "add",
                "type", "wifi",
                "con-name", ssid,
                "ifname", iface,
                "ssid", ssid,
                "connection.autoconnect", "yes" if autoconnect else "no",
                "wifi-sec.key-mgmt", key_mgmt,
            ]
            if hidden:
                add_args.extend(["wifi.hidden", "yes"])
            rc_add, out_add, err_add = _nmcli(add_args)
            if rc_add != 0:
                return False, _friendly_nm_error(err_add), False
            # Extrai UUID recém-criado
            for tok in out_add.replace("(", " ").replace(")", " ").split():
                if len(tok) == 36 and tok.count("-") == 4:
                    created_uuid = tok
                    break
            if not created_uuid:
                found = _find_saved_wifi_for_ssid(ssid)
                if found:
                    created_uuid = found["uuid"]
            target_uuid = created_uuid

        if not target_uuid:
            return False, "Não foi possível preparar o perfil da rede.", False

        # Grava a senha nova no perfil via stdin (sem expor no ps) e confirma relendo
        ok_pw, err_pw = _set_wifi_secret(
            target_uuid, pw_key, password, "Não foi possível gravar a nova senha da rede."
        )
        if not ok_pw:
            if created_uuid:
                _nmcli(["connection", "delete", "uuid", created_uuid])
            elif old_secret is not None:
                _set_wifi_secret(target_uuid, pw_key, old_secret, "")
            return False, err_pw, False

        rc_up, _o, err_up = _nmcli(["-w", "25", "connection", "up", "uuid", target_uuid, "passwd-file", pw_file], timeout=35)
        if rc_up == 0:
            _nmcli(["connection", "modify", "uuid", target_uuid, "connection.autoconnect", "yes" if autoconnect else "no"])
            return True, "", False

        # Se falhou e nós criamos o perfil agora, remove para não deixar lixo
        if created_uuid:
            _nmcli(["connection", "delete", "uuid", created_uuid])
        elif old_secret is not None:
            _set_wifi_secret(target_uuid, pw_key, old_secret, "")
        return False, _friendly_nm_error(err_up), _is_password_error(err_up)
    finally:
        _remove_file_safe(pw_file)


# ---------------------------------------------------------------------------
# Diálogos reutilizáveis
# ---------------------------------------------------------------------------

def _ask_wifi_password_dialog(app, ssid, hidden_mode=False, initial_warning="", default_auto=True):
    """
    Exibe diálogo para conectar a rede protegida ou oculta.
    Retorna dict {ssid, password, security, autoconnect} ou None se cancelado.
    """
    title = "Conectar a uma rede oculta" if hidden_mode else f"Conectar a {ssid}"
    dlg = Gtk.Dialog(
        title=title,
        transient_for=app,
        flags=Gtk.DialogFlags.MODAL | Gtk.DialogFlags.DESTROY_WITH_PARENT,
    )
    dlg.set_default_size(380, -1)
    dlg.add_button("Cancelar", Gtk.ResponseType.CANCEL)
    ok_btn = dlg.add_button("Conectar", Gtk.ResponseType.OK)
    ok_btn.get_style_context().add_class("suggested-action")
    dlg.set_default_response(Gtk.ResponseType.OK)

    area = dlg.get_content_area()
    area.set_spacing(10)
    area.set_margin_start(16)
    area.set_margin_end(16)
    area.set_margin_top(14)
    area.set_margin_bottom(10)

    if initial_warning:
        warn = Gtk.Label(label=initial_warning, xalign=0)
        warn.set_line_wrap(True)
        warn.set_max_width_chars(44)
        area.pack_start(warn, False, False, 0)

    ssid_entry = None
    sec_combo = None
    if hidden_mode:
        area.pack_start(Gtk.Label(label="Nome da rede (SSID):", xalign=0), False, False, 0)
        ssid_entry = Gtk.Entry()
        ssid_entry.set_placeholder_text("Digite o nome exato da rede")
        ssid_entry.set_text(ssid or "")
        area.pack_start(ssid_entry, False, False, 0)

        area.pack_start(Gtk.Label(label="Tipo de segurança:", xalign=0), False, False, 0)
        sec_combo = Gtk.ComboBoxText()
        sec_combo.append("WPA2", "WPA / WPA2 / WPA3 (mais comum)")
        sec_combo.append("", "Aberta (sem senha)")
        sec_combo.append("WEP", "WEP (antiga)")
        sec_combo.set_active(0)
        area.pack_start(sec_combo, False, False, 0)

    pw_lbl = Gtk.Label(label="Senha da rede:", xalign=0)
    area.pack_start(pw_lbl, False, False, 0)
    pw_entry = Gtk.Entry()
    pw_entry.set_visibility(False)
    pw_entry.set_invisible_char("•")
    pw_entry.set_activates_default(True)
    pw_entry.set_placeholder_text("Digite a senha do Wi-Fi")
    area.pack_start(pw_entry, False, False, 0)

    show_cb = Gtk.CheckButton(label="Mostrar senha")
    show_cb.connect("toggled", lambda b: pw_entry.set_visibility(b.get_active()))
    area.pack_start(show_cb, False, False, 0)

    auto_cb = Gtk.CheckButton(label="Conectar automaticamente")
    auto_cb.set_active(default_auto)
    area.pack_start(auto_cb, False, False, 0)

    if sec_combo is not None:
        def _on_sec_changed(cb):
            need_pw = cb.get_active_id() != ""
            pw_lbl.set_sensitive(need_pw)
            pw_entry.set_sensitive(need_pw)
            show_cb.set_sensitive(need_pw)
        sec_combo.connect("changed", _on_sec_changed)

    dlg.show_all()
    resp = dlg.run()
    result = None
    if resp == Gtk.ResponseType.OK:
        chosen_ssid = ssid_entry.get_text().strip() if ssid_entry else ssid
        chosen_sec = sec_combo.get_active_id() if sec_combo else "WPA2"
        chosen_pw = pw_entry.get_text()
        result = {
            "ssid": chosen_ssid,
            "password": chosen_pw,
            "security": chosen_sec,
            "autoconnect": auto_cb.get_active(),
        }
    dlg.destroy()
    return result


# ---------------------------------------------------------------------------
# 1. Página: Wi-Fi
# ---------------------------------------------------------------------------

def _load_wifi_state(rescan=False):
    wifi_on = _get_wifi_radio()
    if not wifi_on:
        return {"wifi_on": False, "networks": [], "saved_map": {}, "active_uuid": "", "active_auto": False}

    if rescan:
        _nmcli(["-w", "10", "device", "wifi", "rescan"], timeout=20)

    saved_list = _get_saved_wifi_connections()
    saved_map = {}
    for c in saved_list:
        ssid = _get_connection_ssid(c["uuid"]) or c["name"]
        saved_map[ssid] = c

    rc, out, _ = _nmcli([
        "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY,BSSID",
        "device", "wifi", "list",
    ])
    by_ssid = {}
    if rc == 0:
        for line in out.splitlines():
            parts = _split_terse(line)
            if len(parts) < 4:
                continue
            in_use = parts[0].strip() == "*"
            ssid = parts[1]
            if not ssid:
                continue
            try:
                signal = int(parts[2])
            except ValueError:
                signal = 0
            security = parts[3].strip()
            if security == "--":
                security = ""

            prev = by_ssid.get(ssid)
            if prev is None or (in_use and not prev["in_use"]) or (in_use == prev["in_use"] and signal > prev["signal"]):
                by_ssid[ssid] = {
                    "in_use": in_use,
                    "ssid": ssid,
                    "signal": signal,
                    "security": security,
                    "secured": bool(security),
                }

    networks = sorted(
        by_ssid.values(),
        key=lambda n: (0 if n["in_use"] else (1 if n["ssid"] in saved_map else 2), -n["signal"], n["ssid"].lower()),
    )

    active_uuid = ""
    active_auto = False
    for n in networks:
        if n["in_use"]:
            saved = saved_map.get(n["ssid"])
            if saved:
                active_uuid = saved["uuid"]
                active_auto = saved["autoconnect"]
            break

    return {
        "wifi_on": True,
        "networks": networks,
        "saved_map": saved_map,
        "active_uuid": active_uuid,
        "active_auto": active_auto,
    }


def _build_wifi(app, box):
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    content.pack_start(ui.loading(), False, False, 0)
    box.pack_start(content, False, False, 0)

    def _populate(data, err, rescan_done=False):
        if not ui.alive(box):
            return
        _clear_box(content)
        if err:
            content.pack_start(ui.make_card("Erro ao carregar Wi-Fi", str(err), "dialog-error"), False, False, 0)
            content.show_all()
            return

        wifi_on = data["wifi_on"]

        def _toggle_wifi(state):
            rc, _o, e = _nmcli(["radio", "wifi", "on" if state else "off"])
            if rc != 0:
                raise RuntimeError(_friendly_nm_error(e))
            ui.run_bg(lambda: _load_wifi_state(False), lambda d, er: _populate(d, er))
            return True

        content.pack_start(
            ui.switch_row(
                "Wi-Fi",
                "Ativado" if wifi_on else "Desativado",
                "network-wireless",
                wifi_on,
                _toggle_wifi,
            ),
            False, False, 0,
        )

        # Atalhos no estilo Windows 11
        content.pack_start(
            ui.make_card(
                "Gerenciar redes conhecidas",
                "Ver senhas salvas e esquecer redes antigas",
                "network-wireless",
                on_click=lambda *_: app.open_subpage("pg_rede", "redes_conhecidas"),
            ),
            False, False, 0,
        )
        content.pack_start(
            ui.make_card(
                "Propriedades da conexão ativa",
                "Endereço IP, DNS, endereço físico e conexão medida",
                "preferences-system-network",
                on_click=lambda *_: app.open_subpage("pg_rede", "propriedades"),
            ),
            False, False, 0,
        )

        if not wifi_on:
            content.pack_start(
                ui.make_card(
                    "Wi-Fi desligado",
                    "Ative o botão acima para ver as redes sem fio próximas.",
                    "network-wireless-offline-symbolic",
                ),
                False, False, 0,
            )
            content.show_all()
            return

        # Ações rápidas: Atualizar lista e Rede oculta
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        refresh_btn = ui.button("Atualizar lista", lambda *_: _do_refresh())
        hidden_btn = ui.button("Conectar a rede oculta", lambda *_: _on_hidden_click())
        actions.pack_start(refresh_btn, False, False, 0)
        actions.pack_start(hidden_btn, False, False, 0)
        content.pack_start(ui.section("Redes disponíveis"), False, False, 4)
        content.pack_start(actions, False, False, 2)

        def _do_refresh():
            refresh_btn.set_sensitive(False)
            refresh_btn.set_label("Atualizando...")
            ui.run_bg(
                lambda: _load_wifi_state(True),
                lambda d, er: _populate(d, er, rescan_done=True),
            )

        def _attempt_connect(ssid, password, hidden, autoconnect, security, retry_on_pw_err=True, btn=None):
            if btn is not None:
                btn.set_sensitive(False)
                btn.set_label("Conectando...")
            ui.run_bg(
                lambda: _connect_wifi_network(ssid, password, hidden, autoconnect, security),
                lambda res, e: _after_connect(ssid, hidden, autoconnect, security, res, e, retry_on_pw_err, btn),
            )

        def _after_connect(ssid, hidden, autoconnect, security, res, e, retry_on_pw_err, btn=None):
            if not ui.alive(box):
                return
            if btn is not None:
                btn.set_sensitive(True)
                btn.set_label("Conectar a rede oculta" if hidden else "Conectar")
            if e:
                ui.error(app, "Erro ao conectar", _friendly_nm_error(str(e)))
                return
            ok, msg, is_pw_err = res
            if ok:
                app.reload_page()
                return
            if is_pw_err and retry_on_pw_err:
                ui.error(app, "Senha incorreta", msg)
                dlg_res = _ask_wifi_password_dialog(
                    app, ssid, hidden_mode=hidden,
                    initial_warning="A senha anterior não funcionou. Confira e digite novamente:",
                    default_auto=autoconnect,
                )
                if dlg_res and dlg_res["ssid"]:
                    _attempt_connect(
                        dlg_res["ssid"], dlg_res["password"], hidden,
                        dlg_res["autoconnect"], dlg_res["security"] if hidden else security,
                        btn=btn,
                    )
            else:
                ui.error(app, "Não foi possível conectar", msg)

        def _on_hidden_click():
            dlg_res = _ask_wifi_password_dialog(app, "", hidden_mode=True, default_auto=True)
            if not dlg_res:
                return
            if not dlg_res["ssid"]:
                ui.error(app, "Nome inválido", "Digite o nome da rede oculta.")
                return
            _attempt_connect(
                dlg_res["ssid"], dlg_res["password"], True,
                dlg_res["autoconnect"], dlg_res["security"],
                btn=hidden_btn,
            )

        networks = data["networks"]
        saved_map = data["saved_map"]
        active_uuid = data["active_uuid"]

        if not networks:
            content.pack_start(
                ui.make_card(
                    "Nenhuma rede encontrada",
                    "Tente clicar em \"Atualizar lista\" ou aproxime-se do roteador.",
                    "network-wireless-offline-symbolic",
                ),
                False, False, 0,
            )
            content.show_all()
            return

        for net in networks:
            ssid = net["ssid"]
            saved = saved_map.get(ssid)
            sig_txt = f"{_signal_label(net['signal'])} ({net['signal']}%)"
            sec_txt = "Protegida" if net["secured"] else "Aberta"
            if net["in_use"]:
                subtitle = f"Conectada • {sig_txt} • {sec_txt}"
            elif saved:
                subtitle = f"Salva • {sig_txt} • {sec_txt}"
            else:
                subtitle = f"{sig_txt} • {sec_txt}"

            right = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            if net["secured"]:
                lock = Gtk.Image.new_from_icon_name("changes-prevent-symbolic", Gtk.IconSize.MENU)
                lock.set_tooltip_text("Rede protegida por senha")
                right.pack_start(lock, False, False, 0)

            if net["in_use"]:
                def _on_disconnect(_b, u=active_uuid, s=ssid):
                    def _work():
                        if u:
                            return _nmcli(["connection", "down", "uuid", u])
                        return _nmcli(["connection", "down", "id", s])
                    ui.run_bg(
                        _work,
                        lambda r, e: ui.alive(box) and (
                            app.reload_page() if (not e and r[0] == 0)
                            else ui.error(app, "Desconectar", _friendly_nm_error(str(e) if e else r[2]))
                        ),
                    )
                disc_btn = ui.button("Desconectar", _on_disconnect)
                right.pack_start(disc_btn, False, False, 0)
            else:
                def _on_connect(_b, n=net, sv=saved):
                    if sv:
                        _attempt_connect(n["ssid"], "", False, sv["autoconnect"], n["security"], btn=_b)
                    elif n["secured"]:
                        dlg_res = _ask_wifi_password_dialog(app, n["ssid"], hidden_mode=False, default_auto=True)
                        if dlg_res:
                            _attempt_connect(
                                n["ssid"], dlg_res["password"], False,
                                dlg_res["autoconnect"], n["security"],
                                btn=_b,
                            )
                    else:
                        _attempt_connect(n["ssid"], "", False, True, "", btn=_b)
                conn_btn = ui.button("Conectar", _on_connect, primary=(saved is not None))
                right.pack_start(conn_btn, False, False, 0)

            content.pack_start(
                ui.make_card(ssid, subtitle, _signal_icon(net["signal"]), right_widget=right),
                False, False, 0,
            )

            # Opção "Conectar automaticamente" logo abaixo da rede ativa
            if net["in_use"] and active_uuid:
                def _toggle_auto(state, u=active_uuid):
                    rc, _o, _e = _nmcli(["connection", "modify", "uuid", u, "connection.autoconnect", "yes" if state else "no"])
                    return rc == 0
                content.pack_start(
                    ui.switch_row(
                        "Conectar automaticamente",
                        "Conectar a esta rede quando ela estiver ao alcance",
                        "emblem-synchronizing-symbolic",
                        data["active_auto"],
                        _toggle_auto,
                    ),
                    False, False, 0,
                )

        content.show_all()

    ui.run_bg(lambda: _load_wifi_state(False), _populate)


# ---------------------------------------------------------------------------
# 2. Página: Redes conhecidas
# ---------------------------------------------------------------------------

def _build_redes_conhecidas(app, box):
    box.pack_start(_make_back_row(app, "wifi", "← Voltar para Wi-Fi"), False, False, 0)
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    content.pack_start(ui.loading(), False, False, 0)
    box.pack_start(content, False, False, 0)

    def _populate(saved_list, err):
        if not ui.alive(box):
            return
        _clear_box(content)
        if err:
            content.pack_start(ui.make_card("Erro ao listar redes", str(err), "dialog-error"), False, False, 0)
            content.show_all()
            return
        if not saved_list:
            content.pack_start(
                ui.make_card(
                    "Nenhuma rede salva",
                    "Quando você se conectar a uma rede Wi-Fi, ela aparecerá aqui.",
                    "network-wireless",
                ),
                False, False, 0,
            )
            content.show_all()
            return

        for conn in saved_list:
            name = conn["name"]
            uuid = conn["uuid"]
            auto_txt = "Conexão automática ativada" if conn["autoconnect"] else "Conexão automática desativada"

            right = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)

            def _on_show_pw(_b, u=uuid, n=name):
                if not ui.confirm(
                    app,
                    "Mostrar senha salva",
                    f"Deseja exibir a senha salva da rede \"{n}\" na tela?",
                    ok="Mostrar senha",
                ):
                    return

                def _fetch():
                    rc, out, err_s = _nmcli(["-s", "-e", "no", "-g", "802-11-wireless-security.psk", "connection", "show", "uuid", u])
                    if rc == 0 and out.strip():
                        return out.strip(), ""
                    rc2, out2, _ = _nmcli(["-s", "-e", "no", "-g", "802-11-wireless-security.wep-key0", "connection", "show", "uuid", u])
                    if rc2 == 0 and out2.strip():
                        return out2.strip(), ""
                    return "", err_s

                def _done(res, e):
                    if not ui.alive(box):
                        return
                    if e:
                        ui.error(app, "Senha salva", _friendly_nm_error(str(e)))
                        return
                    pw, err_s = res
                    if pw:
                        ui.info(app, f"Senha de \"{n}\"", f"Senha salva: {pw}")
                    elif err_s:
                        ui.error(app, "Senha salva", _friendly_nm_error(err_s))
                    else:
                        ui.info(app, f"Senha de \"{n}\"", "Esta rede não possui senha salva (rede aberta).")

                ui.run_bg(_fetch, _done)

            def _on_forget(_b, u=uuid, n=name):
                if not ui.confirm(
                    app,
                    "Esquecer rede",
                    f"Tem certeza de que deseja esquecer a rede \"{n}\"?\nSerá necessário digitar a senha novamente para conectar.",
                    ok="Esquecer",
                    danger=True,
                ):
                    return
                ui.run_bg(
                    lambda: _nmcli(["connection", "delete", "uuid", u]),
                    lambda r, e: ui.alive(box) and (
                        app.reload_page() if (not e and r[0] == 0)
                        else ui.error(app, "Esquecer rede", _friendly_nm_error(str(e) if e else r[2]))
                    ),
                )

            right.pack_start(ui.button("Ver senha", _on_show_pw), False, False, 0)
            right.pack_start(ui.button("Esquecer", _on_forget, danger=True), False, False, 0)

            content.pack_start(ui.make_card(name, auto_txt, "network-wireless", right_widget=right), False, False, 0)

        content.show_all()

    ui.run_bg(_get_saved_wifi_connections, _populate)


# ---------------------------------------------------------------------------
# 3. Página: Propriedades da conexão ativa
# ---------------------------------------------------------------------------

def _get_conn_ipv4_settings(uuid):
    fields = [
        "ipv4.method",
        "ipv4.addresses",
        "ipv4.gateway",
        "ipv4.dns",
        "ipv4.ignore-auto-dns",
        "connection.metered",
    ]
    res = {}
    for f in fields:
        rc, out, _ = _nmcli(["-e", "no", "-g", f, "connection", "show", "uuid", uuid])
        res[f] = out.strip() if rc == 0 else ""
    return res


def _apply_ipv4_and_reconnect(uuid, changes, backup):
    """
    Aplica alterações IPv4 em uma conexão e reconecta.
    Se falhar, restaura automaticamente o backup anterior.
    Retorna (ok: bool, msg: str).
    """
    mod_args = ["connection", "modify", "uuid", uuid]
    for k, v in changes.items():
        mod_args.extend([k, v])
    rc, _o, err = _nmcli(mod_args)
    if rc == 0:
        rc_up, _o2, err_up = _nmcli(["-w", "20", "connection", "up", "uuid", uuid], timeout=30)
        if rc_up == 0:
            valid = True
            err = ""
            if changes.get("ipv4.method") == "manual":
                gw = (changes.get("ipv4.gateway") or "").strip()
                if gw:
                    gw_ok = False
                    for _attempt in range(3):
                        rc_p, _op, _ep = ui.run(["env", "LC_ALL=C", "ping", "-c", "1", "-W", "2", gw], timeout=5)
                        if rc_p == 0:
                            gw_ok = True
                            break
                    if not gw_ok:
                        rc_n, out_n, _en = ui.run(["env", "LC_ALL=C", "ip", "neigh", "show", gw], timeout=5)
                        if rc_n == 0 and out_n.strip():
                            up_n = out_n.upper()
                            if (
                                "FAILED" not in up_n
                                and "INCOMPLETE" not in up_n
                                and any(tok in up_n for tok in ("LLADDR", "REACHABLE", "STALE", "DELAY", "PROBE"))
                            ):
                                gw_ok = True
                    if not gw_ok:
                        valid = False
                        err = f"O roteador ({gw}) não respondeu com as novas configurações de IP."
            elif changes.get("ipv4.ignore-auto-dns") == "yes" and changes.get("ipv4.dns"):
                rc_dns, out_dns, _ed = ui.run(["env", "LC_ALL=C", "getent", "hosts", "www.google.com"], timeout=5)
                if rc_dns != 0 or not out_dns.strip():
                    valid = False
                    err = "Não foi possível resolver nomes de sites com os servidores DNS informados."
            if valid:
                return True, ""
        else:
            err = err_up

    # Volta ao estado anterior
    revert_args = ["connection", "modify", "uuid", uuid]
    for k, v in backup.items():
        if k == "connection.metered":
            continue
        revert_args.extend([k, v])
    _nmcli(revert_args)
    _nmcli(["-w", "20", "connection", "up", "uuid", uuid], timeout=30)
    return False, f"As configurações não funcionaram e os valores anteriores foram restaurados.\n\nDetalhe: {_friendly_nm_error(err)}"


def _edit_ip_dialog(app, current_details, current_settings):
    dlg = Gtk.Dialog(
        title="Editar atribuição de IP",
        transient_for=app,
        flags=Gtk.DialogFlags.MODAL | Gtk.DialogFlags.DESTROY_WITH_PARENT,
    )
    dlg.set_default_size(390, -1)
    dlg.add_button("Cancelar", Gtk.ResponseType.CANCEL)
    ok_btn = dlg.add_button("Salvar", Gtk.ResponseType.OK)
    ok_btn.get_style_context().add_class("suggested-action")

    area = dlg.get_content_area()
    area.set_spacing(8)
    area.set_margin_start(16)
    area.set_margin_end(16)
    area.set_margin_top(14)
    area.set_margin_bottom(10)

    mode_cb = Gtk.ComboBoxText()
    mode_cb.append("auto", "Automático (DHCP)")
    mode_cb.append("manual", "Manual")
    is_manual = current_settings.get("ipv4.method") == "manual"
    mode_cb.set_active_id("manual" if is_manual else "auto")
    area.pack_start(mode_cb, False, False, 0)

    fields_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    fields_box.pack_start(Gtk.Label(label="Endereço IPv4:", xalign=0), False, False, 0)
    ip_entry = Gtk.Entry()
    ip_entry.set_placeholder_text("Ex.: 192.168.1.50")
    ip_entry.set_text(current_details.get("ipv4", ""))
    fields_box.pack_start(ip_entry, False, False, 0)

    fields_box.pack_start(Gtk.Label(label="Máscara de sub-rede:", xalign=0), False, False, 0)
    mask_entry = Gtk.Entry()
    mask_entry.set_placeholder_text("Ex.: 255.255.255.0 ou 24")
    mask_entry.set_text(current_details.get("netmask", "255.255.255.0"))
    fields_box.pack_start(mask_entry, False, False, 0)

    fields_box.pack_start(Gtk.Label(label="Gateway padrão:", xalign=0), False, False, 0)
    gw_entry = Gtk.Entry()
    gw_entry.set_placeholder_text("Ex.: 192.168.1.1")
    gw_entry.set_text(current_details.get("gateway", ""))
    fields_box.pack_start(gw_entry, False, False, 0)

    area.pack_start(fields_box, False, False, 0)

    def _sync_sens(*_):
        fields_box.set_sensitive(mode_cb.get_active_id() == "manual")
    mode_cb.connect("changed", _sync_sens)
    _sync_sens()

    dlg.show_all()
    while True:
        resp = dlg.run()
        if resp != Gtk.ResponseType.OK:
            dlg.destroy()
            return None
        mode = mode_cb.get_active_id()
        if mode == "auto":
            dlg.destroy()
            return {
                "ipv4.method": "auto",
                "ipv4.addresses": "",
                "ipv4.gateway": "",
            }
        ip_s = ip_entry.get_text().strip()
        mask_s = mask_entry.get_text().strip()
        gw_s = gw_entry.get_text().strip()
        try:
            ipaddress.IPv4Address(ip_s)
        except ValueError:
            ui.error(app, "Endereço IP inválido", "Digite um endereço IPv4 válido (ex.: 192.168.1.50).")
            continue
        try:
            prefix = _netmask_to_prefix(mask_s)
        except ValueError:
            ui.error(app, "Máscara inválida", "Digite uma máscara válida (ex.: 255.255.255.0 ou 24).")
            continue
        if gw_s:
            try:
                ipaddress.IPv4Address(gw_s)
            except ValueError:
                ui.error(app, "Gateway inválido", "Digite um gateway IPv4 válido (ex.: 192.168.1.1).")
                continue
        dlg.destroy()
        return {
            "ipv4.method": "manual",
            "ipv4.addresses": f"{ip_s}/{prefix}",
            "ipv4.gateway": gw_s,
        }


def _edit_dns_dialog(app, current_details, current_settings):
    dlg = Gtk.Dialog(
        title="Editar atribuição de servidor DNS",
        transient_for=app,
        flags=Gtk.DialogFlags.MODAL | Gtk.DialogFlags.DESTROY_WITH_PARENT,
    )
    dlg.set_default_size(390, -1)
    dlg.add_button("Cancelar", Gtk.ResponseType.CANCEL)
    ok_btn = dlg.add_button("Salvar", Gtk.ResponseType.OK)
    ok_btn.get_style_context().add_class("suggested-action")

    area = dlg.get_content_area()
    area.set_spacing(8)
    area.set_margin_start(16)
    area.set_margin_end(16)
    area.set_margin_top(14)
    area.set_margin_bottom(10)

    mode_cb = Gtk.ComboBoxText()
    mode_cb.append("auto", "Automático (DHCP)")
    mode_cb.append("manual", "Manual")
    is_manual = (
        current_settings.get("ipv4.ignore-auto-dns") == "yes"
        or bool(current_settings.get("ipv4.dns", "").strip())
    )
    mode_cb.set_active_id("manual" if is_manual else "auto")
    area.pack_start(mode_cb, False, False, 0)

    dns_list = current_details.get("dns", [])
    fields_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    fields_box.pack_start(Gtk.Label(label="DNS preferencial:", xalign=0), False, False, 0)
    d1_entry = Gtk.Entry()
    d1_entry.set_placeholder_text("Ex.: 1.1.1.1 ou 8.8.8.8")
    d1_entry.set_text(dns_list[0] if len(dns_list) >= 1 else "")
    fields_box.pack_start(d1_entry, False, False, 0)

    fields_box.pack_start(Gtk.Label(label="DNS alternativo (opcional):", xalign=0), False, False, 0)
    d2_entry = Gtk.Entry()
    d2_entry.set_placeholder_text("Ex.: 1.0.0.1 ou 8.8.4.4")
    d2_entry.set_text(dns_list[1] if len(dns_list) >= 2 else "")
    fields_box.pack_start(d2_entry, False, False, 0)

    area.pack_start(fields_box, False, False, 0)

    def _sync_sens(*_):
        fields_box.set_sensitive(mode_cb.get_active_id() == "manual")
    mode_cb.connect("changed", _sync_sens)
    _sync_sens()

    dlg.show_all()
    while True:
        resp = dlg.run()
        if resp != Gtk.ResponseType.OK:
            dlg.destroy()
            return None
        if mode_cb.get_active_id() == "auto":
            dlg.destroy()
            return {
                "ipv4.dns": "",
                "ipv4.ignore-auto-dns": "no",
            }
        d1 = d1_entry.get_text().strip()
        d2 = d2_entry.get_text().strip()
        if not d1:
            ui.error(app, "DNS obrigatório", "Digite ao menos o servidor DNS preferencial.")
            continue
        servers = []
        try:
            ipaddress.IPv4Address(d1)
            servers.append(d1)
            if d2:
                ipaddress.IPv4Address(d2)
                servers.append(d2)
        except ValueError:
            ui.error(app, "DNS inválido", "Digite endereços IPv4 válidos para os servidores DNS.")
            continue
        dlg.destroy()
        return {
            "ipv4.dns": " ".join(servers),
            "ipv4.ignore-auto-dns": "yes",
        }


def _build_propriedades(app, box):
    box.pack_start(_make_back_row(app, "wifi", "← Voltar para Wi-Fi"), False, False, 0)
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    content.pack_start(ui.loading(), False, False, 0)
    box.pack_start(content, False, False, 0)

    selected_uuid = [None]

    def _load(uuid_hint=None):
        actives = _get_active_connections()
        if not actives:
            return {"actives": [], "chosen": None, "details": None, "settings": None}
        chosen = actives[0]
        if uuid_hint:
            for a in actives:
                if a["uuid"] == uuid_hint:
                    chosen = a
                    break
        details = _get_device_details(chosen["device"])
        settings = _get_conn_ipv4_settings(chosen["uuid"])
        return {"actives": actives, "chosen": chosen, "details": details, "settings": settings}

    def _populate(data, err):
        if not ui.alive(box):
            return
        _clear_box(content)
        if err:
            content.pack_start(ui.make_card("Erro ao ler propriedades", str(err), "dialog-error"), False, False, 0)
            content.show_all()
            return
        if not data["actives"]:
            content.pack_start(
                ui.make_card(
                    "Nenhuma conexão ativa",
                    "Conecte-se a uma rede Wi-Fi ou cabo Ethernet para ver as propriedades.",
                    "network-offline-symbolic",
                ),
                False, False, 0,
            )
            content.show_all()
            return

        actives = data["actives"]
        chosen = data["chosen"]
        details = data["details"]
        settings = data["settings"]
        selected_uuid[0] = chosen["uuid"]

        if len(actives) > 1:
            opts = [(a["uuid"], f"{a['name']} ({a['device']})") for a in actives]
            def _on_pick(new_uuid):
                ui.run_bg(lambda: _load(new_uuid), _populate)
                return True
            content.pack_start(
                ui.combo_row("Conexão ativa", "Escolha qual rede deseja inspecionar", "network-workgroup", opts, chosen["uuid"], _on_pick),
                False, False, 0,
            )

        content.pack_start(ui.section("Conexão medida"), False, False, 4)
        is_metered = settings.get("connection.metered", "") == "yes"

        def _toggle_metered(state):
            rc, _o, _e = _nmcli(["connection", "modify", "uuid", chosen["uuid"], "connection.metered", "yes" if state else "no"])
            return rc == 0

        content.pack_start(
            ui.switch_row(
                "Definir como conexão medida",
                "Ajuda a economizar dados em redes limitadas (como roteador de celular)",
                "network-cellular-signal-good-symbolic",
                is_metered,
                _toggle_metered,
            ),
            False, False, 0,
        )

        content.pack_start(ui.section("Atribuição de IP e DNS"), False, False, 4)
        ip_mode_txt = "Manual" if settings.get("ipv4.method") == "manual" else "Automático (DHCP)"
        dns_mode_txt = (
            "Manual"
            if (settings.get("ipv4.ignore-auto-dns") == "yes" or settings.get("ipv4.dns"))
            else "Automático (DHCP)"
        )

        def _apply_with_watchdog(changes, backup, err_title, dlg_title):
            uuid = chosen["uuid"]
            revert_args = ["connection", "modify", "uuid", uuid]
            for k, v in backup.items():
                if k == "connection.metered":
                    continue
                revert_args.extend([k, v])
            fd, marker_path = tempfile.mkstemp(prefix="win11-nm-keep-")
            os.close(fd)
            watchdog = subprocess.Popen(
                [
                    sys.executable, "-c",
                    "import os, subprocess, sys, time\n"
                    "marker, uuid = sys.argv[1], sys.argv[2]\n"
                    "revert = sys.argv[3:]\n"
                    "def read_marker():\n"
                    "    try:\n"
                    "        with open(marker, 'r', encoding='utf-8') as f:\n"
                    "            return f.read().strip()\n"
                    "    except OSError:\n"
                    "        return ''\n"
                    "t_start = time.monotonic()\n"
                    "total_deadline = t_start + 90.0\n"
                    "applied_at = None\n"
                    "do_revert = True\n"
                    "while True:\n"
                    "    state = read_marker()\n"
                    "    if state == 'keep':\n"
                    "        do_revert = False\n"
                    "        break\n"
                    "    if state == 'revert':\n"
                    "        do_revert = True\n"
                    "        break\n"
                    "    now = time.monotonic()\n"
                    "    if state == 'applied' and applied_at is None:\n"
                    "        applied_at = now\n"
                    "    if applied_at is not None and (now - applied_at) >= 16.0:\n"
                    "        do_revert = True\n"
                    "        break\n"
                    "    if now >= total_deadline:\n"
                    "        do_revert = True\n"
                    "        break\n"
                    "    time.sleep(0.5)\n"
                    "try:\n"
                    "    os.unlink(marker)\n"
                    "except OSError:\n"
                    "    pass\n"
                    "if do_revert:\n"
                    "    subprocess.run(['env', 'LC_ALL=C', 'nmcli', *revert], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)\n"
                    "    subprocess.run(['env', 'LC_ALL=C', 'nmcli', '-w', '20', 'connection', 'up', 'uuid', uuid], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)\n",
                    marker_path,
                    uuid,
                    *revert_args,
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )

            def _wait_watchdog(timeout_s, terminate_on_timeout=False):
                try:
                    watchdog.wait(timeout=timeout_s)
                except subprocess.TimeoutExpired:
                    if terminate_on_timeout:
                        try:
                            watchdog.terminate()
                        except OSError:
                            pass
                except OSError:
                    pass
                _remove_file_safe(marker_path)

            def _after_apply(res, e):
                if e or not res[0]:
                    # Em falha controlada, _apply_ipv4_and_reconnect já reverteu.
                    _write_marker_atomic(marker_path, "revert" if e else "keep")
                    if ui.alive(box):
                        ui.error(app, err_title, str(e) if e else res[1])
                    ui.run_bg(lambda: _wait_watchdog(5 if not e else 55, terminate_on_timeout=not e))
                    return
                if not ui.alive(box):
                    # Tela já foi fechada/trocada durante a aplicação: nunca gravar keep.
                    _write_marker_atomic(marker_path, "revert")
                    ui.run_bg(lambda: _wait_watchdog(55, terminate_on_timeout=False))
                    return
                # Inicia contagem de 16 s no watchdog a partir da aplicação confirmada.
                _write_marker_atomic(marker_path, "applied")
                rem = [15]
                cdlg = Gtk.Dialog(
                    title=dlg_title,
                    transient_for=app,
                    flags=Gtk.DialogFlags.MODAL | Gtk.DialogFlags.DESTROY_WITH_PARENT,
                )
                cdlg.set_default_size(390, -1)
                cdlg.add_button("Reverter agora", Gtk.ResponseType.CANCEL)
                kbtn = cdlg.add_button("Manter alterações", Gtk.ResponseType.OK)
                kbtn.get_style_context().add_class("suggested-action")
                cdlg.set_default_response(Gtk.ResponseType.OK)
                carea = cdlg.get_content_area()
                carea.set_spacing(10)
                carea.set_margin_start(16)
                carea.set_margin_end(16)
                carea.set_margin_top(14)
                carea.set_margin_bottom(10)
                clbl = Gtk.Label(
                    label=f"As configurações foram aplicadas e validadas.\nDeseja manter as alterações? (Voltando ao anterior em {rem[0]} s)",
                    xalign=0,
                )
                clbl.set_line_wrap(True)
                clbl.set_max_width_chars(44)
                carea.pack_start(clbl, False, False, 0)
                tid_box = [0]

                def _tick():
                    rem[0] -= 1
                    if rem[0] <= 0:
                        tid_box[0] = 0
                        cdlg.response(Gtk.ResponseType.CANCEL)
                        return False
                    clbl.set_text(
                        f"As configurações foram aplicadas e validadas.\nDeseja manter as alterações? (Voltando ao anterior em {rem[0]} s)"
                    )
                    return True

                tid_box[0] = GLib.timeout_add_seconds(1, _tick)
                cdlg.show_all()
                resp = cdlg.run()
                if tid_box[0]:
                    GLib.source_remove(tid_box[0])
                cdlg.destroy()
                if resp == Gtk.ResponseType.OK:
                    _write_marker_atomic(marker_path, "keep")
                    ui.run_bg(
                        lambda: _wait_watchdog(5, terminate_on_timeout=True),
                        lambda *_: ui.alive(box) and ui.run_bg(lambda: _load(uuid), _populate),
                    )
                else:
                    # Cancelar, tempo esgotado ou janela fechada (NONE/DELETE_EVENT): NUNCA gravar keep.
                    _write_marker_atomic(marker_path, "revert")
                    ui.run_bg(
                        lambda: _wait_watchdog(55, terminate_on_timeout=False),
                        lambda *_: ui.alive(box) and (
                            ui.info(app, "Alterações revertidas", "Os valores anteriores foram restaurados."),
                            ui.run_bg(lambda: _load(uuid), _populate),
                        ),
                    )

            ui.run_bg(lambda: _apply_ipv4_and_reconnect(uuid, changes, backup), _after_apply)

        def _on_edit_ip(_b):
            changes = _edit_ip_dialog(app, details, settings)
            if not changes:
                return
            backup = {
                "ipv4.method": settings.get("ipv4.method") or "auto",
                "ipv4.addresses": settings.get("ipv4.addresses") or "",
                "ipv4.gateway": settings.get("ipv4.gateway") or "",
                "ipv4.dns": settings.get("ipv4.dns") or "",
                "ipv4.ignore-auto-dns": settings.get("ipv4.ignore-auto-dns") or "no",
            }
            if changes.get("ipv4.method") == "manual" and not (settings.get("ipv4.dns") or "").strip():
                dns_fb = [d for d in (details.get("dns") or []) if d]
                if not dns_fb:
                    gw_fb = (changes.get("ipv4.gateway") or details.get("gateway") or "").strip()
                    if gw_fb:
                        dns_fb = [gw_fb]
                if dns_fb:
                    changes["ipv4.dns"] = " ".join(dns_fb)
                    changes["ipv4.ignore-auto-dns"] = "yes"
            _apply_with_watchdog(changes, backup, "Alteração de IP", "Manter alterações de rede?")

        def _on_edit_dns(_b):
            changes = _edit_dns_dialog(app, details, settings)
            if not changes:
                return
            backup = {
                "ipv4.dns": settings.get("ipv4.dns") or "",
                "ipv4.ignore-auto-dns": settings.get("ipv4.ignore-auto-dns") or "no",
            }
            _apply_with_watchdog(changes, backup, "Alteração de DNS", "Manter alterações de DNS?")

        content.pack_start(
            ui.make_card("Atribuição de IP", ip_mode_txt, "preferences-system-network", right_widget=ui.button("Editar", _on_edit_ip)),
            False, False, 0,
        )
        content.pack_start(
            ui.make_card("Atribuição de servidor DNS", dns_mode_txt, "network-server-symbolic", right_widget=ui.button("Editar", _on_edit_dns)),
            False, False, 0,
        )

        content.pack_start(ui.section("Propriedades"), False, False, 4)
        content.pack_start(_make_info_row("Nome da conexão", chosen["name"], "network-wireless"), False, False, 0)
        content.pack_start(_make_info_row("Endereço IPv4", details["ipv4"]), False, False, 0)
        content.pack_start(_make_info_row("Máscara de sub-rede", details["netmask"]), False, False, 0)
        content.pack_start(_make_info_row("Gateway padrão", details["gateway"]), False, False, 0)
        content.pack_start(_make_info_row("Servidores DNS", ", ".join(details["dns"])), False, False, 0)
        content.pack_start(_make_info_row("Endereço físico (MAC)", details["mac"]), False, False, 0)
        content.pack_start(_make_info_row("Velocidade do link", details["speed"]), False, False, 0)
        content.show_all()

    ui.run_bg(lambda: _load(None), _populate)


# ---------------------------------------------------------------------------
# 4. Página: Ethernet
# ---------------------------------------------------------------------------

def _load_ethernet_data():
    rc, out, _ = _nmcli(["-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"])
    eths = []
    if rc == 0:
        for line in out.splitlines():
            parts = _split_terse(line)
            if len(parts) >= 4 and parts[1] == "ethernet":
                eths.append({
                    "device": parts[0],
                    "state": parts[2],
                    "connection": parts[3],
                    "details": _get_device_details(parts[0]),
                })
    return eths


def _build_ethernet(app, box):
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    content.pack_start(ui.loading(), False, False, 0)
    box.pack_start(content, False, False, 0)

    def _populate(eths, err):
        if not ui.alive(box):
            return
        _clear_box(content)
        if err:
            content.pack_start(ui.make_card("Erro ao ler Ethernet", str(err), "dialog-error"), False, False, 0)
            content.show_all()
            return
        if not eths:
            content.pack_start(
                ui.make_card(
                    "Nenhum adaptador Ethernet encontrado",
                    "Este computador não possui porta de rede por cabo detectada.",
                    "network-wired-offline-symbolic",
                ),
                False, False, 0,
            )
            content.show_all()
            return

        for eth in eths:
            st = eth["state"].lower()
            connected = st.startswith("connected") or st == "conectado"
            dev = eth["device"]
            d = eth["details"]
            if connected:
                status_txt = f"Conectado • {eth['connection'] or dev}"
                icon = "network-wired"
                btn = ui.button(
                    "Desconectar",
                    lambda _b, dv=dev: ui.run_bg(
                        lambda: _nmcli(["device", "disconnect", dv]),
                        lambda *_: ui.alive(box) and app.reload_page(),
                    ),
                )
            elif "unavailable" in st or "indispon" in st:
                status_txt = "Cabo de rede desconectado"
                icon = "network-wired-offline-symbolic"
                btn = ui.button("Atualizar", lambda *_: app.reload_page())
            else:
                status_txt = "Desconectado"
                icon = "network-wired-offline-symbolic"
                btn = ui.button(
                    "Conectar",
                    lambda _b, dv=dev: ui.run_bg(
                        lambda: _nmcli(["device", "connect", dv]),
                        lambda r, e: ui.alive(box) and (
                            app.reload_page() if (not e and r[0] == 0)
                            else ui.error(app, "Ethernet", _friendly_nm_error(str(e) if e else r[2]))
                        ),
                    ),
                    primary=True,
                )

            content.pack_start(ui.make_card(f"Ethernet ({dev})", status_txt, icon, right_widget=btn), False, False, 0)

            if connected:
                content.pack_start(
                    ui.make_card(
                        "Editar IP, DNS e conexão medida",
                        "Abrir propriedades completas desta conexão",
                        "preferences-system-network",
                        on_click=lambda *_: app.open_subpage("pg_rede", "propriedades"),
                    ),
                    False, False, 0,
                )
                content.pack_start(ui.section("Propriedades"), False, False, 4)
                content.pack_start(_make_info_row("Endereço IPv4", d["ipv4"]), False, False, 0)
                content.pack_start(_make_info_row("Máscara de sub-rede", d["netmask"]), False, False, 0)
                content.pack_start(_make_info_row("Gateway padrão", d["gateway"]), False, False, 0)
                content.pack_start(_make_info_row("Servidores DNS", ", ".join(d["dns"])), False, False, 0)
                content.pack_start(_make_info_row("Endereço físico (MAC)", d["mac"]), False, False, 0)
                content.pack_start(_make_info_row("Velocidade do link", d["speed"]), False, False, 0)
            else:
                content.pack_start(
                    ui.make_card(
                        "Dica",
                        "Verifique se o cabo de rede está bem encaixado no computador e no roteador.",
                        "dialog-information-symbolic",
                    ),
                    False, False, 0,
                )

        content.show_all()

    ui.run_bg(_load_ethernet_data, _populate)


# ---------------------------------------------------------------------------
# 5. Página: Modo avião
# ---------------------------------------------------------------------------

def _get_bluetooth_power():
    rc, out, _ = ui.run(["env", "LC_ALL=C", "bluetoothctl", "show"], timeout=6)
    if rc != 0:
        return None
    for line in out.splitlines():
        s = line.strip()
        if s.startswith("Powered:"):
            return s.split(":", 1)[1].strip().lower() == "yes"
    return False


def _load_aviao_data():
    wifi_on = _get_wifi_radio()
    rc, out, _ = _nmcli(["-t", "-f", "WIFI,WWAN", "radio", "all"])
    wwan_on = False
    if rc == 0 and out:
        parts = _split_terse(out.splitlines()[0])
        if len(parts) >= 2:
            wwan_on = parts[1].strip().lower() in ("enabled", "ativado")
    bt_on = _get_bluetooth_power()
    airplane = (not wifi_on) and (not wwan_on) and (bt_on is not True)
    return {
        "airplane": airplane,
        "wifi_on": wifi_on,
        "wwan_on": wwan_on,
        "bt_on": bt_on,
    }


def _build_aviao(app, box):
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    content.pack_start(ui.loading(), False, False, 0)
    box.pack_start(content, False, False, 0)

    def _populate(data, err):
        if not ui.alive(box):
            return
        _clear_box(content)
        if err:
            content.pack_start(ui.make_card("Erro ao verificar rádios", str(err), "dialog-error"), False, False, 0)
            content.show_all()
            return

        def _toggle_airplane(enable):
            target = "off" if enable else "on"
            rc_all, _o, e_all = _nmcli(["radio", "all", target])
            if data["bt_on"] is not None:
                ui.run(["env", "LC_ALL=C", "bluetoothctl", "power", target], timeout=6)
            if rc_all != 0:
                raise RuntimeError(_friendly_nm_error(e_all))
            ui.run_bg(_load_aviao_data, _populate)
            return True

        content.pack_start(
            ui.switch_row(
                "Modo avião",
                "Interrompe todas as comunicações sem fio (Wi-Fi e Bluetooth)",
                "airplane-mode-symbolic",
                data["airplane"],
                _toggle_airplane,
            ),
            False, False, 0,
        )

        content.pack_start(ui.section("Dispositivos sem fio"), False, False, 4)

        def _toggle_wifi(state):
            rc, _o, _e = _nmcli(["radio", "wifi", "on" if state else "off"])
            if rc == 0:
                ui.run_bg(_load_aviao_data, _populate)
                return True
            return False

        content.pack_start(
            ui.switch_row(
                "Wi-Fi",
                "Ativado" if data["wifi_on"] else "Desativado",
                "network-wireless",
                data["wifi_on"],
                _toggle_wifi,
            ),
            False, False, 0,
        )

        if data["bt_on"] is None:
            content.pack_start(
                ui.make_card(
                    "Bluetooth",
                    "Nenhum adaptador Bluetooth disponível",
                    "bluetooth-disabled-symbolic",
                ),
                False, False, 0,
            )
        else:
            def _toggle_bt(state):
                rc, _o, _e = ui.run(["env", "LC_ALL=C", "bluetoothctl", "power", "on" if state else "off"], timeout=8)
                if rc == 0:
                    ui.run_bg(_load_aviao_data, _populate)
                    return True
                return False

            content.pack_start(
                ui.switch_row(
                    "Bluetooth",
                    "Ativado" if data["bt_on"] else "Desativado",
                    "bluetooth",
                    data["bt_on"],
                    _toggle_bt,
                ),
                False, False, 0,
            )

        content.show_all()

    ui.run_bg(_load_aviao_data, _populate)


# ---------------------------------------------------------------------------
# 6. Página: Ponto de acesso móvel (Hotspot)
# ---------------------------------------------------------------------------

def _find_hotspot_profile():
    """Localiza o perfil de hotspot (mode=ap) salvo, se existir."""
    rc, out, _ = _nmcli(["-t", "-f", "NAME,UUID,TYPE", "connection", "show"])
    if rc != 0:
        return None
    active_uuids = {a["uuid"] for a in _get_active_connections()}
    for line in out.splitlines():
        parts = _split_terse(line)
        if len(parts) < 3 or parts[2] != "802-11-wireless":
            continue
        uuid = parts[1]
        rc_m, mode, _ = _nmcli(["-e", "no", "-g", "802-11-wireless.mode", "connection", "show", "uuid", uuid])
        if rc_m == 0 and mode.strip().lower() == "ap":
            rc_s, ssid, _ = _nmcli(["-e", "no", "-g", "802-11-wireless.ssid", "connection", "show", "uuid", uuid])
            rc_p, pw, _ = _nmcli(["-s", "-e", "no", "-g", "802-11-wireless-security.psk", "connection", "show", "uuid", uuid])
            return {
                "name": parts[0],
                "uuid": uuid,
                "active": uuid in active_uuids,
                "ssid": ssid.strip() if rc_s == 0 else parts[0],
                "password": pw.strip() if rc_p == 0 else "",
            }
    return None


def _start_hotspot(ssid, password):
    """Inicia ponto de acesso móvel usando passwd-file 0600 (senha fora do ps)."""
    iface = _get_first_wifi_device()
    if not iface:
        return False, "Nenhum adaptador Wi-Fi encontrado para compartilhar a conexão."
    if not _get_wifi_radio():
        _nmcli(["radio", "wifi", "on"])

    existing = _find_hotspot_profile()
    pw_file = None
    created_uuid = None
    try:
        pw_file = _create_passwd_file({"802-11-wireless-security.psk": password})
        if existing:
            uuid = existing["uuid"]
            rc_mod, _o, err_mod = _nmcli([
                "connection", "modify", "uuid", uuid,
                "802-11-wireless.ssid", ssid,
                "802-11-wireless.mode", "ap",
                "ipv4.method", "shared",
                "ipv6.method", "ignore",
                "wifi-sec.key-mgmt", "wpa-psk",
            ])
            if rc_mod != 0:
                return False, _friendly_nm_error(err_mod)
        else:
            rc_add, out_add, err_add = _nmcli([
                "connection", "add",
                "type", "wifi",
                "ifname", iface,
                "con-name", "Hotspot",
                "autoconnect", "no",
                "ssid", ssid,
                "mode", "ap",
                "ipv4.method", "shared",
                "ipv6.method", "ignore",
                "wifi-sec.key-mgmt", "wpa-psk",
            ])
            if rc_add != 0:
                return False, _friendly_nm_error(err_add)
            uuid = None
            for tok in out_add.replace("(", " ").replace(")", " ").split():
                if len(tok) == 36 and tok.count("-") == 4:
                    uuid = tok
                    break
            if not uuid:
                prof = _find_hotspot_profile()
                uuid = prof["uuid"] if prof else None
            if not uuid:
                return False, "Não foi possível criar o perfil do ponto de acesso."
            created_uuid = uuid

        # Grava a senha nova via stdin (sem aparecer em argumentos/ps) e confirma relendo
        ok_pw, err_pw = _set_wifi_secret(
            uuid, "802-11-wireless-security.psk", password, "Não foi possível gravar a nova senha do ponto de acesso."
        )
        if not ok_pw:
            if created_uuid:
                _nmcli(["connection", "delete", "uuid", created_uuid])
            return False, err_pw

        rc_up, _o, err_up = _nmcli(["-w", "25", "connection", "up", "uuid", uuid, "passwd-file", pw_file], timeout=35)
        if rc_up != 0:
            if created_uuid:
                _nmcli(["connection", "delete", "uuid", created_uuid])
            return False, _friendly_nm_error(err_up)
        return True, ""
    finally:
        _remove_file_safe(pw_file)


def _stop_hotspot(uuid):
    if uuid:
        rc, _o, err = _nmcli(["connection", "down", "uuid", uuid])
        return rc == 0, _friendly_nm_error(err) if rc != 0 else ""
    return True, ""


def _build_hotspot(app, box):
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    content.pack_start(ui.loading(), False, False, 0)
    box.pack_start(content, False, False, 0)

    def _populate(prof, err):
        if not ui.alive(box):
            return
        _clear_box(content)
        if err:
            content.pack_start(ui.make_card("Erro ao verificar ponto de acesso", str(err), "dialog-error"), False, False, 0)
            content.show_all()
            return

        active = bool(prof and prof["active"])
        default_ssid = (prof["ssid"] if prof and prof["ssid"] else f"{socket.gethostname()}-WiFi")
        default_pw = (prof["password"] if prof else "")
        active_uuid = (prof["uuid"] if prof else "")

        content.pack_start(ui.section("Configuração da rede compartilhada"), False, False, 2)

        ssid_entry = Gtk.Entry()
        ssid_entry.set_text(default_ssid)
        ssid_entry.set_placeholder_text("Nome da rede")
        ssid_entry.set_width_chars(24)
        ssid_entry.set_sensitive(not active)
        content.pack_start(
            ui.make_card("Nome da rede", "Nome que aparecerá nos outros aparelhos", "network-wireless-hotspot", right_widget=ssid_entry),
            False, False, 0,
        )

        pw_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        pw_entry = Gtk.Entry()
        pw_entry.set_visibility(False)
        pw_entry.set_invisible_char("•")
        pw_entry.set_text(default_pw)
        pw_entry.set_placeholder_text("Mínimo 8 caracteres")
        pw_entry.set_width_chars(20)
        pw_entry.set_sensitive(not active)
        show_cb = Gtk.CheckButton(label="Mostrar")
        show_cb.connect("toggled", lambda b: pw_entry.set_visibility(b.get_active()))
        pw_box.pack_start(pw_entry, False, False, 0)
        pw_box.pack_start(show_cb, False, False, 0)
        content.pack_start(
            ui.make_card("Senha da rede", "Use pelo menos 8 caracteres para proteger o acesso", "changes-prevent-symbolic", right_widget=pw_box),
            False, False, 0,
        )

        def _on_toggle(_b):
            if active:
                ui.run_bg(
                    lambda: _stop_hotspot(active_uuid),
                    lambda r, e: ui.alive(box) and (
                        app.reload_page() if (not e and r[0])
                        else ui.error(app, "Ponto de acesso", str(e) if e else r[1])
                    ),
                )
            else:
                ssid = ssid_entry.get_text().strip()
                pw = pw_entry.get_text()
                if not ssid:
                    ui.error(app, "Nome obrigatório", "Digite um nome para a rede do ponto de acesso.")
                    return
                if len(pw) < 8:
                    ui.error(app, "Senha curta demais", "A senha do ponto de acesso precisa ter pelo menos 8 caracteres.")
                    return
                toggle_btn.set_sensitive(False)
                toggle_btn.set_label("Ativando...")
                ui.run_bg(
                    lambda: _start_hotspot(ssid, pw),
                    lambda r, e: ui.alive(box) and (
                        app.reload_page() if (not e and r[0])
                        else (
                            toggle_btn.set_sensitive(True),
                            toggle_btn.set_label("Ativar ponto de acesso"),
                            ui.error(app, "Ponto de acesso", str(e) if e else r[1]),
                        )
                    ),
                )

        toggle_btn = ui.button(
            "Desativar ponto de acesso" if active else "Ativar ponto de acesso",
            _on_toggle,
            primary=(not active),
            danger=active,
        )
        content.pack_start(
            ui.make_card(
                "Ponto de acesso móvel",
                "Ativado — outros aparelhos podem se conectar agora" if active else "Desativado",
                "network-wireless-hotspot",
                right_widget=toggle_btn,
            ),
            False, False, 0,
        )

        content.pack_start(
            ui.make_card(
                "Aviso",
                "Ao ativar o ponto de acesso, o computador pode desconectar temporariamente do Wi-Fi atual.",
                "dialog-information-symbolic",
            ),
            False, False, 0,
        )
        content.show_all()

    ui.run_bg(_find_hotspot_profile, _populate)


# ---------------------------------------------------------------------------
# 7. Página: VPN
# ---------------------------------------------------------------------------

def _load_vpn_data():
    rc, out, _ = _nmcli(["-t", "-f", "NAME,UUID,TYPE", "connection", "show"])
    active_uuids = {a["uuid"] for a in _get_active_connections()}
    vpns = []
    if rc == 0:
        for line in out.splitlines():
            parts = _split_terse(line)
            if len(parts) >= 3 and parts[2] in ("vpn", "wireguard"):
                vpns.append({
                    "name": parts[0],
                    "uuid": parts[1],
                    "type": parts[2],
                    "active": parts[1] in active_uuids,
                })
    return vpns


def _open_connection_editor(app):
    try:
        subprocess.Popen(["nm-connection-editor"], start_new_session=True)
    except (FileNotFoundError, OSError):
        ui.error(app, "Adicionar VPN", "Não foi possível abrir o editor de conexões de rede.")


def _build_vpn(app, box):
    add_btn = ui.button("Adicionar VPN", lambda *_: _open_connection_editor(app), primary=True)
    box.pack_start(
        ui.make_card(
            "Conexões VPN",
            "Adicione uma nova rede privada virtual usando o assistente de conexões",
            "network-vpn-symbolic",
            right_widget=add_btn,
        ),
        False, False, 0,
    )

    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    content.pack_start(ui.loading(), False, False, 0)
    box.pack_start(content, False, False, 0)

    def _populate(vpns, err):
        if not ui.alive(box):
            return
        _clear_box(content)
        if err:
            content.pack_start(ui.make_card("Erro ao listar VPNs", str(err), "dialog-error"), False, False, 0)
            content.show_all()
            return
        if not vpns:
            content.pack_start(
                ui.make_card(
                    "Nenhuma VPN configurada",
                    "Clique em \"Adicionar VPN\" acima para configurar uma nova conexão.",
                    "network-vpn-symbolic",
                ),
                False, False, 0,
            )
            content.show_all()
            return

        content.pack_start(ui.section("VPNs salvas"), False, False, 2)
        for v in vpns:
            def _toggle(state, u=v["uuid"]):
                cmd = ["connection", "up" if state else "down", "uuid", u]
                rc, _o, _e = _nmcli(cmd, timeout=25)
                if rc == 0:
                    ui.run_bg(_load_vpn_data, _populate)
                    return True
                return False

            content.pack_start(
                ui.switch_row(
                    v["name"],
                    "Conectada" if v["active"] else "Desconectada",
                    "network-vpn-symbolic",
                    v["active"],
                    _toggle,
                ),
                False, False, 0,
            )
        content.show_all()

    ui.run_bg(_load_vpn_data, _populate)


# ---------------------------------------------------------------------------
# 8. Página: Firewall (UFW — somente status e Ativar; NUNCA desativar)
# ---------------------------------------------------------------------------

def _read_ufw_conf_initial():
    """Lê /etc/ufw/ufw.conf sem senha para obter um estado inicial aproximado."""
    try:
        with open("/etc/ufw/ufw.conf", "r", encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith("#"):
                    continue
                if s.startswith("ENABLED="):
                    val = s.split("=", 1)[1].strip().strip("\"'").lower()
                    if val == "yes":
                        return "active"
                    if val == "no":
                        return "inactive"
    except OSError:
        pass
    return "unknown"


def _check_ufw_status():
    rc, out, err = ui.run(["pkexec", "ufw", "status"], timeout=180)
    if rc == 0:
        low = out.lower()
        if "inactive" in low or "inativo" in low:
            return {"state": "inactive", "detail": ""}
        if "active" in low or "ativo" in low:
            return {"state": "active", "detail": ""}
        return {"state": "unknown", "detail": out}
    if rc in (126, 127):
        return {"state": "cancelled", "detail": "A verificação precisa da senha de administrador."}
    low_err = (err or "").lower()
    if "not found" in low_err or "no such file" in low_err:
        return {"state": "missing", "detail": "O componente de firewall não está instalado neste sistema."}
    return {"state": "error", "detail": err or "Não foi possível verificar o estado do firewall."}


def _enable_ufw():
    rc, _out, err = ui.run(["pkexec", "ufw", "enable"], timeout=180, input_text="y\n")
    if rc == 0:
        return True, ""
    if rc in (126, 127):
        return False, "Ativação cancelada porque a senha de administrador não foi informada."
    return False, err or "Não foi possível ativar o firewall."


def _build_firewall(app, box):
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    content.pack_start(ui.loading(), False, False, 0)
    box.pack_start(content, False, False, 0)

    def _do_verify(*_):
        _clear_box(content)
        content.pack_start(ui.loading(), False, False, 0)
        content.show_all()
        ui.run_bg(_check_ufw_status, _populate)

    def _populate_initial(conf_state, _err):
        if not ui.alive(box):
            return
        _clear_box(content)
        verify_btn = ui.button("Verificar", _do_verify, primary=True)
        if conf_state == "active":
            title = "Firewall configurado como ativado"
            subtitle = "Pela configuração do sistema, o firewall está ativado. Clique em \"Verificar\" para confirmar o estado atual (será pedida a senha de administrador)."
            icon = "security-high-symbolic"
        elif conf_state == "inactive":
            title = "Firewall configurado como desativado"
            subtitle = "Pela configuração do sistema, o firewall parece desativado. Clique em \"Verificar\" para confirmar ou ativar (será pedida a senha de administrador)."
            icon = "security-low-symbolic"
        else:
            title = "Status do firewall"
            subtitle = "Clique em \"Verificar\" para consultar o estado atual do firewall (será pedida a senha de administrador)."
            icon = "security-medium-symbolic"
        content.pack_start(
            ui.make_card(title, subtitle, icon, right_widget=verify_btn),
            False, False, 0,
        )
        content.show_all()

    def _populate(data, err):
        if not ui.alive(box):
            return
        _clear_box(content)
        if err:
            content.pack_start(ui.make_card("Erro ao verificar firewall", str(err), "dialog-error"), False, False, 0)
            content.show_all()
            return

        state = data["state"]
        if state == "active":
            content.pack_start(
                ui.make_card(
                    "Firewall ativado",
                    "O firewall está ligado e protegendo este computador contra acessos externos não autorizados.",
                    "security-high-symbolic",
                ),
                False, False, 0,
            )
            content.pack_start(
                ui.make_card(
                    "Proteção recomendada",
                    "Para sua segurança, mantenha o firewall sempre ativado.",
                    "dialog-information-symbolic",
                ),
                False, False, 0,
            )
        elif state == "inactive":
            def _on_enable(_b):
                en_btn.set_sensitive(False)
                en_btn.set_label("Ativando...")
                ui.run_bg(
                    _enable_ufw,
                    lambda r, e: ui.alive(box) and (
                        ui.run_bg(_check_ufw_status, _populate) if (not e and r[0])
                        else (
                            en_btn.set_sensitive(True),
                            en_btn.set_label("Ativar firewall"),
                            ui.error(app, "Ativar firewall", str(e) if e else r[1]),
                        )
                    ),
                )
            en_btn = ui.button("Ativar firewall", _on_enable, primary=True)
            content.pack_start(
                ui.make_card(
                    "Firewall desativado",
                    "Seu computador está sem a proteção básica de rede. Recomendamos ativar agora.",
                    "security-low-symbolic",
                    right_widget=en_btn,
                ),
                False, False, 0,
            )
        elif state == "cancelled":
            retry = ui.button("Verificar novamente", _do_verify, primary=True)
            content.pack_start(
                ui.make_card(
                    "Verificação cancelada",
                    data["detail"],
                    "dialog-password-symbolic",
                    right_widget=retry,
                ),
                False, False, 0,
            )
        else:
            retry = ui.button("Tentar novamente", _do_verify)
            content.pack_start(
                ui.make_card(
                    "Não foi possível consultar o firewall",
                    data["detail"] or "Tente novamente em alguns instantes.",
                    "dialog-warning-symbolic",
                    right_widget=retry,
                ),
                False, False, 0,
            )
        content.show_all()

    ui.run_bg(_read_ufw_conf_initial, _populate_initial)


# ---------------------------------------------------------------------------
# 9. Página: Diagnóstico de rede
# ---------------------------------------------------------------------------

def _diag_step_adapter():
    rc, out, _ = _nmcli(["-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"])
    if rc != 0:
        return False, "Não foi possível verificar as placas de rede.", ""
    for line in out.splitlines():
        parts = _split_terse(line)
        if len(parts) >= 4 and parts[1] in ("wifi", "ethernet"):
            st = parts[2].lower()
            if st.startswith("connected") or st == "conectado":
                tipo = "Wi-Fi" if parts[1] == "wifi" else "cabo (Ethernet)"
                return True, f"Conectado por {tipo} ({parts[3] or parts[0]}).", parts[0]
    return False, "Nenhuma placa está conectada a uma rede. Ligue o Wi-Fi ou conecte o cabo de rede.", ""


def _diag_step_gateway(device):
    details = _get_device_details(device)
    gw = details.get("gateway", "")
    if not gw:
        return False, "Não foi encontrado o endereço do roteador.", ""
    rc, _o, _e = ui.run(["env", "LC_ALL=C", "ping", "-c", "2", "-W", "2", gw], timeout=8)
    if rc == 0:
        return True, f"Roteador respondeu normalmente ({gw}).", gw
    return False, f"O roteador ({gw}) não respondeu. Tente desligar e ligar o roteador novamente.", gw


def _diag_step_dns():
    old_to = socket.getdefaulttimeout()
    try:
        socket.setdefaulttimeout(4)
        socket.getaddrinfo("www.google.com", 443)
        return True, "Os endereços de sites estão sendo traduzidos corretamente."
    except OSError:
        return False, "Não foi possível encontrar endereços de sites (problema de DNS)."
    finally:
        socket.setdefaulttimeout(old_to)


def _diag_step_internet():
    try:
        req = urllib.request.Request("http://connectivitycheck.gstatic.com/generate_204", method="HEAD")
        with urllib.request.urlopen(req, timeout=4) as resp:
            if 200 <= resp.status < 400:
                return True, "Acesso à internet funcionando normalmente."
    except Exception:
        pass
    rc, _o, _e = ui.run(["env", "LC_ALL=C", "ping", "-c", "2", "-W", "2", "1.1.1.1"], timeout=8)
    if rc == 0:
        return True, "A internet está acessível, mas pode haver bloqueio em alguns sites."
    return False, "Sem acesso à internet no momento. Verifique se o provedor ou modem está funcionando."


def _build_diagnostico(app, box):
    run_btn = ui.button("Executar novamente", lambda *_: app.reload_page(), primary=True)
    box.pack_start(
        ui.make_card(
            "Diagnóstico de rede",
            "Testa placa de rede, roteador, DNS e acesso à internet em sequência",
            "network-wireless",
            right_widget=run_btn,
        ),
        False, False, 0,
    )

    steps_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    box.pack_start(steps_box, False, False, 0)

    def _add_step(title, subtitle, icon):
        steps_box.pack_start(ui.make_card(title, subtitle, icon), False, False, 0)
        steps_box.show_all()

    def _run_sequence():
        run_btn.set_sensitive(False)
        _clear_box(steps_box)

        def _step1():
            return _diag_step_adapter()

        def _after1(res, err):
            if not ui.alive(box):
                return
            ok, msg, dev = (False, str(err), "") if err else res
            _add_step("1. Placa de rede", msg, "emblem-ok-symbolic" if ok else "dialog-error-symbolic")
            if not ok:
                _add_step("Resultado", "Conecte-se a uma rede Wi-Fi ou cabo Ethernet antes de continuar os testes.", "dialog-warning-symbolic")
                run_btn.set_sensitive(True)
                return
            ui.run_bg(lambda: _diag_step_gateway(dev), _after2)

        def _after2(res, err):
            if not ui.alive(box):
                return
            ok, msg, _gw = (False, str(err), "") if err else res
            _add_step("2. Roteador", msg, "emblem-ok-symbolic" if ok else "dialog-error-symbolic")
            if not ok:
                _add_step("Resultado", "O computador está na rede, mas não alcança o roteador. Reinicie o roteador e tente novamente.", "dialog-warning-symbolic")
                run_btn.set_sensitive(True)
                return
            ui.run_bg(_diag_step_dns, _after3)

        def _after3(res, err):
            if not ui.alive(box):
                return
            ok, msg = (False, str(err)) if err else res
            _add_step("3. DNS (nomes de sites)", msg, "emblem-ok-symbolic" if ok else "dialog-error-symbolic")
            ui.run_bg(lambda: (_diag_step_internet(), ok), _after4)

        def _after4(res, err):
            if not ui.alive(box):
                return
            if err:
                ok_net, msg_net, ok_dns = False, str(err), False
            else:
                (ok_net, msg_net), ok_dns = res
            _add_step("4. Internet", msg_net, "emblem-ok-symbolic" if ok_net else "dialog-error-symbolic")
            if ok_net and ok_dns:
                summary = "Tudo certo! Sua conexão com a internet está funcionando normalmente."
                icon = "emblem-ok-symbolic"
            elif ok_net and not ok_dns:
                summary = "Há internet, mas o DNS falhou. Tente ajustar o DNS para 1.1.1.1 em Propriedades."
                icon = "dialog-warning-symbolic"
            else:
                summary = "O roteador respondeu, mas a internet não. Pode ser uma falha no modem ou no seu provedor."
                icon = "dialog-warning-symbolic"
            _add_step("Resultado", summary, icon)
            run_btn.set_sensitive(True)

        ui.run_bg(_step1, _after1)

    _run_sequence()


# ---------------------------------------------------------------------------
# Registro das telas do módulo
# ---------------------------------------------------------------------------

PAGES = {
    "wifi": ("Wi-Fi", "Conecte-se a redes sem fio e gerencie suas preferências", _build_wifi),
    "redes_conhecidas": ("Redes conhecidas", "Gerencie as redes Wi-Fi salvas neste computador", _build_redes_conhecidas),
    "propriedades": ("Propriedades da conexão", "Endereço IP, DNS, MAC, velocidade e perfil de rede medida", _build_propriedades),
    "ethernet": ("Ethernet", "Estado e propriedades da conexão por cabo de rede", _build_ethernet),
    "aviao": ("Modo avião", "Interrompa todas as comunicações sem fio", _build_aviao),
    "hotspot": ("Ponto de acesso móvel", "Compartilhe sua conexão de internet com outros dispositivos", _build_hotspot),
    "vpn": ("VPN", "Gerencie suas conexões de rede privada virtual", _build_vpn),
    "firewall": ("Segurança e firewall", "Verifique e ative a proteção de rede do sistema", _build_firewall),
    "diagnostico": ("Diagnóstico de rede", "Teste placa de rede, roteador, DNS e internet passo a passo", _build_diagnostico),
}
