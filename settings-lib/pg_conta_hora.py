#!/usr/bin/env python3
"""
Telas de Contas, Hora e idioma, Acessibilidade, Atualizações, Drivers e Recuperação
para o app Configurações (estilo Windows 11).
Páginas: suas_informacoes, entrada, outros_usuarios, data_hora, idioma,
         acessibilidade, atualizacoes, drivers, recuperacao.
"""
import datetime
import glob
import grp
import json
import os
import pty
import pwd
import re
import select
import shutil
import subprocess
import threading
import time

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GdkPixbuf, GLib, Pango

import tarefa_longa
import ui
import win11_backend as bk

FACE_PATH = os.path.expanduser("~/.face")
STATE_DIR = os.path.expanduser("~/.config/win11-settings")
UPDATE_CHECK_PATH = os.path.join(STATE_DIR, "update_check.json")
PREV_THEME_PATH = os.path.join(STATE_DIR, "prev_theme")
RESTAURAR_SCRIPT = os.path.expanduser("~/.local/share/win11-settings/restaurar.sh")
APT_HISTORY_PATH = "/var/log/apt/history.log"
_UPDATE_STATE = {"installing": False, "checking": False, "text": "", "result": None}

DPI_OPTIONS = [
    ("96", "Padrão (100%)"),
    ("108", "Médio (112%)"),
    ("120", "Grande (125%)"),
    ("132", "Maior (138%)"),
    ("144", "Muito grande (150%)"),
]


def _clear_children(container):
    for child in container.get_children():
        container.remove(child)


def _c_env():
    env = os.environ.copy()
    env["LC_ALL"] = "C"
    env["LANG"] = "C"
    return env


def _get_current_user_info():
    pw = pwd.getpwuid(os.getuid())
    uname = pw.pw_name
    fullname = pw.pw_gecos.split(",")[0].strip() or uname.capitalize()
    is_admin = False
    for gname in ("sudo", "admin"):
        try:
            g = grp.getgrnam(gname)
            if uname in g.gr_mem:
                is_admin = True
                break
        except KeyError:
            continue
    role = "Administrador" if is_admin else "Usuário padrão"
    return {"username": uname, "fullname": fullname, "role": role}


def _save_face_image(src_path):
    pb = GdkPixbuf.Pixbuf.new_from_file(src_path)
    w, h = pb.get_width(), pb.get_height()
    if w <= 0 or h <= 0:
        raise ValueError("Imagem inválida.")
    side = min(w, h)
    x = (w - side) // 2
    y = (h - side) // 2
    cropped = pb.new_subpixbuf(x, y, side, side)
    scaled = cropped.scale_simple(256, 256, GdkPixbuf.InterpType.BILINEAR)
    tmp = FACE_PATH + ".tmp"
    scaled.savev(tmp, "png", [], [])
    os.chmod(tmp, 0o644)
    os.replace(tmp, FACE_PATH)
    return True


def _load_face_widget(size=84):
    if os.path.isfile(FACE_PATH):
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(FACE_PATH, size, size, True)
            return Gtk.Image.new_from_pixbuf(pb)
        except Exception:
            pass
    img = Gtk.Image.new_from_icon_name("avatar-default", Gtk.IconSize.DIALOG)
    img.set_pixel_size(size)
    return img


def _check_autologin():
    files = ["/etc/lightdm/lightdm.conf"]
    if os.path.isdir("/etc/lightdm/lightdm.conf.d"):
        files.extend(sorted(glob.glob("/etc/lightdm/lightdm.conf.d/*.conf")))
    found_any = False
    for path in files:
        if not os.path.isfile(path):
            continue
        found_any = True
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    s = line.strip()
                    if not s or s.startswith("#"):
                        continue
                    if s.startswith("autologin-user="):
                        val = s.split("=", 1)[1].strip()
                        if val:
                            return True, val
        except OSError:
            continue
    if not found_any:
        return None, ""
    return False, ""


def _change_password_pty(current_pw, new_pw, timeout=25):
    """Executa troca de senha via pty sem gravar nem exibir a senha."""
    master = None
    slave = None
    proc = None
    buf = ""
    sent_current = False
    sent_new = False
    sent_confirm = False
    new_pw_rejected = False
    rc = None
    deadline = time.monotonic() + timeout
    try:
        master, slave = pty.openpty()
        proc = subprocess.Popen(
            ["passwd"],
            stdin=slave,
            stdout=slave,
            stderr=slave,
            start_new_session=True,
            close_fds=True,
            env=_c_env(),
        )
        os.close(slave)
        slave = None

        got_eof = False
        while time.monotonic() < deadline:
            r, _, _ = select.select([master], [], [], 0.25)
            if r:
                try:
                    chunk = os.read(master, 4096)
                except OSError:
                    got_eof = True
                    break
                if not chunk:
                    got_eof = True
                    break
                buf += chunk.decode("utf-8", errors="ignore")
                low = buf.lower()
                if sent_new and (
                    "bad password" in low
                    or "longer" in low
                    or "too similar" in low
                    or (not sent_confirm and "new password" in low and "retype" not in low)
                ):
                    new_pw_rejected = True
                    break
                try:
                    if not sent_current and ("current password" in low or "password:" in low):
                        os.write(master, (current_pw + "\n").encode("utf-8"))
                        sent_current = True
                        buf = ""
                    elif sent_current and not sent_new and "new password:" in low and "retype" not in low:
                        os.write(master, (new_pw + "\n").encode("utf-8"))
                        sent_new = True
                        buf = ""
                    elif sent_new and not sent_confirm and ("retype new password" in low or "confirm" in low):
                        os.write(master, (new_pw + "\n").encode("utf-8"))
                        sent_confirm = True
                        buf = ""
                except OSError:
                    got_eof = True
                    break
            polled = proc.poll()
            if polled is not None:
                rc = polled
                break

        if rc is None and got_eof and not new_pw_rejected:
            try:
                rc = proc.wait(timeout=3)
            except (subprocess.TimeoutExpired, OSError):
                pass

        if rc is None:
            try:
                proc.kill()
            except OSError:
                pass
            try:
                rc = proc.wait(timeout=5)
            except (subprocess.TimeoutExpired, OSError):
                if new_pw_rejected:
                    return False, "A senha nova foi recusada pelo sistema. Escolha uma senha mais forte e diferente da atual."
                return False, "Tempo esgotado ao trocar a senha."
    except OSError:
        return False, "Não foi possível iniciar a troca de senha."
    finally:
        if slave is not None:
            try:
                os.close(slave)
            except OSError:
                pass
        if master is not None:
            try:
                os.close(master)
            except OSError:
                pass
        current_pw = None
        new_pw = None

    if new_pw_rejected:
        return False, "A senha nova foi recusada pelo sistema. Escolha uma senha mais forte e diferente da atual."
    if rc == 0:
        return True, "Senha alterada com sucesso."
    low = buf.lower()
    if (
        "bad password" in low
        or "longer" in low
        or "too similar" in low
        or "too short" in low
        or "dictionary" in low
        or "simple" in low
        or "unchanged" in low
    ):
        return False, "A senha nova foi recusada pelo sistema. Escolha uma senha mais forte e diferente da atual."
    if "authentication" in low or "failure" in low or "incorrect" in low or "token manipulation" in low:
        return False, "A senha atual está incorreta ou não foi possível confirmar a troca."
    return False, "Não foi possível alterar a senha. Verifique a senha atual e tente novamente."


def _read_timedate_status():
    info = {"timezone": "Desconhecido", "ntp": False}
    rc, out, _ = ui.run(["timedatectl", "show"])
    if rc == 0:
        for line in out.splitlines():
            if line.startswith("Timezone="):
                info["timezone"] = line.split("=", 1)[1].strip() or "Desconhecido"
            elif line.startswith("NTP="):
                info["ntp"] = line.split("=", 1)[1].strip().lower() == "yes"
    return info


def _list_timezones():
    rc, out, _ = ui.run(["timedatectl", "list-timezones"], timeout=10)
    if rc != 0:
        return []
    return [line.strip() for line in out.splitlines() if line.strip()]


def _read_locale_info():
    lang = ""
    formats = {}
    rc, out, _ = ui.run(["localectl", "status"])
    if rc == 0:
        for line in out.splitlines():
            if "System Locale:" in line:
                part = line.split(":", 1)[1].strip()
                for token in part.split():
                    if token.startswith("LANG="):
                        lang = token.split("=", 1)[1]
                    elif "=" in token:
                        k, v = token.split("=", 1)
                        formats[k] = v
    if not lang:
        lang = os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "pt_BR.UTF-8"
    fmt_time = formats.get("LC_TIME") or os.environ.get("LC_TIME") or lang
    fmt_num = formats.get("LC_NUMERIC") or os.environ.get("LC_NUMERIC") or lang
    fmt_mon = formats.get("LC_MONETARY") or os.environ.get("LC_MONETARY") or lang
    return lang, fmt_time, fmt_num, fmt_mon


def _format_locale_label(code):
    c = (code or "").strip()
    if c.startswith("pt_BR"):
        return "Português (Brasil)"
    if c.startswith("pt_PT"):
        return "Português (Portugal)"
    if c.startswith("en_US"):
        return "Inglês (Estados Unidos)"
    if c.startswith("en_GB"):
        return "Inglês (Reino Unido)"
    if c.startswith("es_"):
        return "Espanhol"
    return c or "Padrão do sistema"


def _load_last_update_check():
    if not os.path.isfile(UPDATE_CHECK_PATH):
        return "Nunca verificado por aqui"
    try:
        with open(UPDATE_CHECK_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return str(data.get("last_check") or "Nunca verificado por aqui")
    except (OSError, ValueError):
        return "Nunca verificado por aqui"


def _save_last_update_check():
    os.makedirs(STATE_DIR, exist_ok=True)
    ts = datetime.datetime.now().strftime("%d/%m/%Y às %H:%M")
    tmp = UPDATE_CHECK_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"last_check": ts}, f, ensure_ascii=False)
    os.replace(tmp, UPDATE_CHECK_PATH)
    return ts


def _parse_mintupdate_list(stdout):
    items = []
    for line in (stdout or "").splitlines():
        s = line.strip()
        if not s:
            continue
        if s.lower().startswith(("type", "tipo", "----", "==")):
            continue
        parts = s.split()
        if len(parts) >= 2:
            pkg = parts[1] if len(parts[0]) <= 12 and parts[0].lower() in ("security", "package", "kernel", "flatpak", "cinnamon") else parts[0]
            ver = parts[2] if len(parts) >= 3 and pkg == parts[1] else (parts[1] if len(parts) >= 2 else "")
            items.append({"raw": s, "pkg": pkg, "version": ver})
        else:
            items.append({"raw": s, "pkg": s, "version": ""})
    return items


def _read_apt_history(limit=15):
    if not os.path.isfile(APT_HISTORY_PATH):
        return []
    entries = []
    try:
        with open(APT_HISTORY_PATH, "r", encoding="utf-8", errors="ignore") as f:
            text = f.read()
    except OSError:
        return []

    blocks = text.split("Start-Date:")
    for blk in blocks[1:]:
        lines = blk.strip().splitlines()
        if not lines:
            continue
        date_str = lines[0].strip()
        action = None
        count = 0
        for line in lines[1:]:
            if line.startswith("Install:"):
                action = "Instalação"
                count = line.count("(") or 1
            elif line.startswith("Upgrade:"):
                action = "Atualização"
                count = line.count("(") or 1
            elif line.startswith("Remove:") or line.startswith("Purge:"):
                action = "Remoção"
                count = line.count("(") or 1
        if action:
            entries.append((date_str, f"{action} de {count} pacote(s)"))
    entries.reverse()
    return entries[:limit]


def _list_timeshift_snapshots():
    snap_root = "/timeshift/snapshots"
    if os.path.isdir(snap_root):
        try:
            names = sorted(
                (n for n in os.listdir(snap_root) if os.path.isdir(os.path.join(snap_root, n))),
                reverse=True,
            )
            return "ok", names
        except PermissionError:
            return "permission", []
        except OSError:
            return "error", []
    return "empty", []


# --- 1. SUAS INFORMAÇÕES ---
def build_suas_informacoes(app, box):
    info = _get_current_user_info()

    avatar_holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    avatar_holder.pack_start(_load_face_widget(84), False, False, 0)

    header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
    header.set_margin_start(14)
    header.set_margin_end(14)
    header.set_margin_top(14)
    header.set_margin_bottom(14)
    header.pack_start(avatar_holder, False, False, 0)

    txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    txt.set_valign(Gtk.Align.CENTER)
    nl = Gtk.Label(label=info["fullname"], xalign=0)
    nl.get_style_context().add_class("page-title")
    rl = Gtk.Label(label=f"Conta local • {info['role']}", xalign=0)
    rl.get_style_context().add_class("card-subtitle")
    ul = Gtk.Label(label=f"Nome de entrada: {info['username']}", xalign=0)
    ul.get_style_context().add_class("card-subtitle")
    txt.pack_start(nl, False, False, 0)
    txt.pack_start(rl, False, False, 0)
    txt.pack_start(ul, False, False, 0)
    header.pack_start(txt, True, True, 0)

    frame = Gtk.Frame()
    frame.set_shadow_type(Gtk.ShadowType.NONE)
    frame.get_style_context().add_class("settings-card")
    frame.add(header)
    box.pack_start(frame, False, False, 0)

    box.pack_start(ui.section("Ajustar sua foto"), False, False, 4)

    def _refresh_avatar():
        if not ui.alive(box):
            return
        _clear_children(avatar_holder)
        avatar_holder.pack_start(_load_face_widget(84), False, False, 0)
        avatar_holder.show_all()

    def _pick_photo(_b):
        dlg = Gtk.FileChooserDialog(
            title="Escolher foto do perfil",
            transient_for=app,
            action=Gtk.FileChooserAction.OPEN,
        )
        dlg.add_buttons("Cancelar", Gtk.ResponseType.CANCEL, "Escolher", Gtk.ResponseType.OK)
        flt = Gtk.FileFilter()
        flt.set_name("Imagens (PNG, JPG, WebP)")
        for pat in ("*.png", "*.jpg", "*.jpeg", "*.webp", "*.PNG", "*.JPG", "*.JPEG"):
            flt.add_pattern(pat)
        dlg.add_filter(flt)
        resp = dlg.run()
        chosen = dlg.get_filename()
        dlg.destroy()
        if resp != Gtk.ResponseType.OK or not chosen:
            return

        ui.run_bg(
            lambda: _save_face_image(chosen),
            lambda ok, err: (
                ui.alive(box)
                and (
                    (_refresh_avatar(), ui.info(app, "Foto atualizada", "A nova foto foi salva para a sua conta."))
                    if ok and not err
                    else ui.error(app, "Não foi possível salvar a foto", str(err or "Tente outra imagem."))
                )
            ),
        )

    def _remove_photo(_b):
        if not os.path.isfile(FACE_PATH):
            return
        if not ui.confirm(app, "Remover foto do perfil", "Deseja remover sua foto atual e voltar ao ícone padrão?", ok="Remover", danger=True):
            return
        try:
            os.remove(FACE_PATH)
            _refresh_avatar()
        except OSError as e:
            ui.error(app, "Não foi possível remover a foto", str(e))

    btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    btns.pack_start(ui.button("Escolher foto", _pick_photo, primary=True), False, False, 0)
    if os.path.isfile(FACE_PATH):
        btns.pack_start(ui.button("Remover", _remove_photo), False, False, 0)

    box.pack_start(
        ui.make_card(
            "Foto da conta",
            "A imagem é redimensionada automaticamente para o seu perfil",
            "camera-photo",
            right_widget=btns,
        ),
        False, False, 0,
    )

    box.pack_start(ui.section("Configurações relacionadas"), False, False, 4)
    box.pack_start(
        ui.make_card(
            "Opções de entrada",
            "Trocar senha e ver status do login automático",
            "dialog-password",
            on_click=lambda *_: app.open_subpage("pg_conta_hora", "entrada"),
        ),
        False, False, 0,
    )
    box.pack_start(
        ui.make_card(
            "Outros usuários",
            "Ver ou adicionar contas locais",
            "system-users",
            on_click=lambda *_: app.open_subpage("pg_conta_hora", "outros_usuarios"),
        ),
        False, False, 0,
    )


# --- 2. OPÇÕES DE ENTRADA ---
def build_entrada(app, box):
    def _open_password_dialog(_b):
        dlg = Gtk.Dialog(
            title="Alterar senha",
            transient_for=app,
            flags=Gtk.DialogFlags.MODAL,
        )
        dlg.add_buttons("Cancelar", Gtk.ResponseType.CANCEL, "Alterar senha", Gtk.ResponseType.OK)
        dlg.set_default_size(380, -1)
        area = dlg.get_content_area()
        area.set_spacing(8)
        area.set_margin_start(16)
        area.set_margin_end(16)
        area.set_margin_top(12)
        area.set_margin_bottom(12)

        note = Gtk.Label(label="Sua senha não é exibida nem salva por este aplicativo.", xalign=0)
        note.get_style_context().add_class("card-subtitle")
        area.pack_start(note, False, False, 2)

        cur_entry = Gtk.Entry()
        cur_entry.set_visibility(False)
        cur_entry.set_placeholder_text("Senha atual")
        new_entry = Gtk.Entry()
        new_entry.set_visibility(False)
        new_entry.set_placeholder_text("Nova senha")
        rep_entry = Gtk.Entry()
        rep_entry.set_visibility(False)
        rep_entry.set_placeholder_text("Confirmar nova senha")

        area.pack_start(cur_entry, False, False, 0)
        area.pack_start(new_entry, False, False, 0)
        area.pack_start(rep_entry, False, False, 0)
        dlg.show_all()

        resp = dlg.run()
        cur_pw = cur_entry.get_text()
        new_pw = new_entry.get_text()
        rep_pw = rep_entry.get_text()
        cur_entry.set_text("")
        new_entry.set_text("")
        rep_entry.set_text("")
        dlg.destroy()

        if resp != Gtk.ResponseType.OK:
            return
        if not cur_pw or not new_pw:
            ui.error(app, "Campos obrigatórios", "Preencha a senha atual e a nova senha.")
            return
        if new_pw != rep_pw:
            ui.error(app, "Senhas diferentes", "A nova senha e a confirmação não coincidem.")
            return
        if cur_pw == new_pw:
            ui.error(app, "Senha igual", "Escolha uma nova senha diferente da atual.")
            return

        def _done(result, err):
            if not ui.alive(box):
                return
            if err or not result:
                ui.error(app, "Erro ao alterar senha", str(err or "Tente novamente."))
                return
            ok, msg = result
            if ok:
                ui.info(app, "Senha alterada", msg)
            else:
                ui.error(app, "Não foi possível alterar a senha", msg)

        ui.run_bg(lambda: _change_password_pty(cur_pw, new_pw), _done)

    box.pack_start(
        ui.make_card(
            "Senha",
            "Altere a senha usada para entrar nesta conta",
            "dialog-password",
            right_widget=ui.button("Alterar senha", _open_password_dialog, primary=True),
        ),
        False, False, 0,
    )

    auto_holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    auto_holder.pack_start(ui.loading(), False, False, 0)
    box.pack_start(auto_holder, False, False, 0)

    def _done(result, err):
        if not ui.alive(box):
            return
        _clear_children(auto_holder)
        if err or result is None:
            auto_holder.pack_start(
                ui.make_card("Entrada automática", "Não foi possível verificar o status (somente leitura).", "system-log-out"),
                False, False, 0,
            )
        else:
            enabled, who = result
            if enabled is True:
                sub = f"Ativada para a conta {who} (somente leitura)"
            elif enabled is False:
                sub = "Desativada — a senha é pedida ao ligar o computador (somente leitura)"
            else:
                sub = "Não foi possível verificar (somente leitura)"
            auto_holder.pack_start(
                ui.make_card("Entrada automática", sub, "security-medium"),
                False, False, 0,
            )
        box.show_all()

    ui.run_bg(_check_autologin, _done)


# --- 3. OUTROS USUÁRIOS ---
def build_outros_usuarios(app, box):
    def _open_add_dialog(_b):
        dlg = Gtk.Dialog(
            title="Adicionar conta local",
            transient_for=app,
            flags=Gtk.DialogFlags.MODAL,
        )
        dlg.add_buttons("Cancelar", Gtk.ResponseType.CANCEL, "Criar conta", Gtk.ResponseType.OK)
        dlg.set_default_size(400, -1)
        area = dlg.get_content_area()
        area.set_spacing(8)
        area.set_margin_start(16)
        area.set_margin_end(16)
        area.set_margin_top(12)
        area.set_margin_bottom(12)

        fn_entry = Gtk.Entry()
        fn_entry.set_placeholder_text("Nome completo (ex.: Maria Silva)")
        un_entry = Gtk.Entry()
        un_entry.set_placeholder_text("Nome de usuário (letras minúsculas, ex.: maria)")
        pw_entry = Gtk.Entry()
        pw_entry.set_visibility(False)
        pw_entry.set_placeholder_text("Senha")
        rp_entry = Gtk.Entry()
        rp_entry.set_visibility(False)
        rp_entry.set_placeholder_text("Confirmar senha")
        adm_chk = Gtk.CheckButton(label="Conceder permissões de administrador")

        for w in (fn_entry, un_entry, pw_entry, rp_entry, adm_chk):
            area.pack_start(w, False, False, 0)
        dlg.show_all()

        resp = dlg.run()
        fullname = fn_entry.get_text().strip()
        username = un_entry.get_text().strip()
        password = pw_entry.get_text()
        repeat = rp_entry.get_text()
        is_admin = adm_chk.get_active()
        pw_entry.set_text("")
        rp_entry.set_text("")
        dlg.destroy()

        if resp != Gtk.ResponseType.OK:
            return
        if not fullname or not username or not password:
            ui.error(app, "Campos obrigatórios", "Preencha nome completo, usuário e senha.")
            return
        if not re.match(r"^[a-z_][a-z0-9_-]{0,31}$", username):
            ui.error(app, "Nome de usuário inválido", "Use apenas letras minúsculas, números, traço ou sublinhado, começando por letra.")
            return
        if password != repeat:
            ui.error(app, "Senhas diferentes", "A senha e a confirmação não coincidem.")
            return

        def _done(result, err):
            if not ui.alive(box):
                return
            if err or not result:
                ui.error(app, "Não foi possível criar a conta", str(err or "Tente novamente."))
                return
            rc, _out, stderr = result
            if rc == 0:
                ui.info(app, "Conta criada", f"A conta {fullname} ({username}) foi adicionada.")
                app.reload_page()
            else:
                ui.error(app, "Não foi possível criar a conta", stderr or "Operação cancelada ou sem permissão.")

        ui.run_bg(lambda: bk.create_local_user(fullname, username, password, is_admin), _done)

    box.pack_start(
        ui.make_card(
            "Adicionar outro usuário",
            "Crie uma nova conta local neste computador",
            "contact-new",
            right_widget=ui.button("Adicionar conta", _open_add_dialog, primary=True),
        ),
        False, False, 0,
    )

    box.pack_start(ui.section("Contas neste computador"), False, False, 4)
    list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    list_box.pack_start(ui.loading(), False, False, 0)
    box.pack_start(list_box, False, False, 0)

    def _done(users, err):
        if not ui.alive(box):
            return
        _clear_children(list_box)
        if err or not users:
            list_box.pack_start(ui.make_card("Nenhuma conta encontrada", ""), False, False, 0)
            box.show_all()
            return
        for u in users:
            list_box.pack_start(
                ui.make_card(
                    u["fullname"],
                    f"{u['username']} • {u['role']}",
                    "avatar-default",
                ),
                False, False, 0,
            )
        box.show_all()

    ui.run_bg(bk.get_local_users, _done)


# --- 4. DATA E HORA ---
def build_data_hora(app, box):
    clock_card = ui.make_card(
        "Data e hora atuais",
        datetime.datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
        "preferences-system-time",
    )
    box.pack_start(clock_card, False, False, 0)

    def _tick():
        if not ui.alive(box):
            return False
        sub = getattr(clock_card, "_subtitle_label", None)
        if sub is not None:
            sub.set_text(datetime.datetime.now().strftime("%d/%m/%Y %H:%M:%S"))
        return True

    GLib.timeout_add_seconds(1, _tick)

    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    content.pack_start(ui.loading(), False, False, 0)
    box.pack_start(content, False, False, 0)

    def _work():
        return _read_timedate_status(), _list_timezones()

    def _done(result, err):
        if not ui.alive(box):
            return
        _clear_children(content)
        if err or not result:
            content.pack_start(ui.make_card("Data e hora", "Não foi possível consultar o relógio do sistema."), False, False, 0)
            box.show_all()
            return
        status, timezones = result
        ntp_on = status["ntp"]
        cur_tz = status["timezone"]

        manual_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

        def _toggle_ntp(val):
            rc, _o, _stderr = ui.run(["pkexec", "timedatectl", "set-ntp", "true" if val else "false"], timeout=180)
            if rc == 0:
                GLib.idle_add(lambda: ui.alive(box) and (manual_frame.set_sensitive(not val), False)[1])
                return True
            if rc in (126, 127):
                raise RuntimeError("Operação cancelada ou sem permissão de administrador.")
            raise RuntimeError(_stderr or "Não foi possível alterar a sincronização automática de horário.")

        content.pack_start(
            ui.switch_row(
                "Definir horário automaticamente",
                "Sincroniza o relógio pela internet",
                "network-transmit-receive",
                ntp_on,
                _toggle_ntp,
            ),
            False, False, 0,
        )

        # Manual controls (enabled only when automatic time is OFF)
        now = datetime.datetime.now()
        d_spin = Gtk.SpinButton.new_with_range(1, 31, 1)
        d_spin.set_value(now.day)
        m_spin = Gtk.SpinButton.new_with_range(1, 12, 1)
        m_spin.set_value(now.month)
        y_spin = Gtk.SpinButton.new_with_range(2020, 2099, 1)
        y_spin.set_value(now.year)
        h_spin = Gtk.SpinButton.new_with_range(0, 23, 1)
        h_spin.set_value(now.hour)
        min_spin = Gtk.SpinButton.new_with_range(0, 59, 1)
        min_spin.set_value(now.minute)

        pick_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        pick_box.pack_start(d_spin, False, False, 0)
        pick_box.pack_start(Gtk.Label(label="/"), False, False, 0)
        pick_box.pack_start(m_spin, False, False, 0)
        pick_box.pack_start(Gtk.Label(label="/"), False, False, 0)
        pick_box.pack_start(y_spin, False, False, 0)
        pick_box.pack_start(Gtk.Label(label="  "), False, False, 0)
        pick_box.pack_start(h_spin, False, False, 0)
        pick_box.pack_start(Gtk.Label(label=":"), False, False, 0)
        pick_box.pack_start(min_spin, False, False, 0)

        def _apply_manual(_b):
            dt_str = f"{int(y_spin.get_value()):04d}-{int(m_spin.get_value()):02d}-{int(d_spin.get_value()):02d} {int(h_spin.get_value()):02d}:{int(min_spin.get_value()):02d}:00"

            def _after(res, e):
                if not ui.alive(box):
                    return
                if e or not res:
                    ui.error(app, "Não foi possível definir a hora", str(e or "Tente novamente."))
                    return
                rc, _o, stderr = res
                if rc == 0:
                    ui.info(app, "Horário atualizado", "A data e a hora foram ajustadas.")
                else:
                    ui.error(app, "Não foi possível definir a hora", stderr or "Verifique a data informada.")

            ui.run_bg(lambda: ui.run(["pkexec", "timedatectl", "set-time", dt_str], timeout=180), _after)

        pick_box.pack_start(ui.button("Aplicar", _apply_manual, primary=True), False, False, 4)
        manual_frame.pack_start(
            ui.make_card(
                "Definir data e hora manualmente",
                "Disponível apenas quando o horário automático está desligado",
                "document-edit",
            ),
            False, False, 0,
        )
        pick_box.set_margin_start(14)
        pick_box.set_margin_top(6)
        manual_frame.pack_start(pick_box, False, False, 0)
        manual_frame.set_sensitive(not ntp_on)
        content.pack_start(manual_frame, False, False, 0)

        # Timezone with search
        content.pack_start(ui.section("Fuso horário"), False, False, 4)
        tz_card = ui.make_card("Fuso horário atual", cur_tz, "preferences-desktop-locale")
        content.pack_start(tz_card, False, False, 0)

        search = Gtk.SearchEntry()
        search.set_placeholder_text("Buscar fuso horário (ex.: Sao_Paulo, Manaus, Recife)")
        content.pack_start(search, False, False, 0)

        tz_list = Gtk.ListBox()
        tz_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        tz_list.get_style_context().add_class("apps-list")
        for tz in timezones:
            row = Gtk.ListBoxRow()
            row.tz_name = tz
            lbl = Gtk.Label(label=tz, xalign=0)
            lbl.set_margin_start(12)
            lbl.set_margin_end(12)
            lbl.set_margin_top(6)
            lbl.set_margin_bottom(6)
            row.add(lbl)
            tz_list.add(row)

        def _tz_filter(row):
            q = search.get_text().strip().lower()
            if not q:
                return True
            return q in row.tz_name.lower()

        tz_list.set_filter_func(_tz_filter)
        search.connect("search-changed", lambda _e: tz_list.invalidate_filter())

        tz_scroll = Gtk.ScrolledWindow()
        tz_scroll.set_min_content_height(180)
        tz_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        tz_scroll.add(tz_list)
        content.pack_start(tz_scroll, False, False, 0)

        def _apply_tz(_b):
            row = tz_list.get_selected_row()
            if row is None:
                ui.error(app, "Selecione um fuso", "Escolha um fuso horário na lista acima.")
                return
            chosen = row.tz_name

            def _after(res, e):
                if not ui.alive(box):
                    return
                if e or not res:
                    ui.error(app, "Não foi possível alterar o fuso", str(e or "Tente novamente."))
                    return
                rc, _o, stderr = res
                if rc == 0:
                    sub = getattr(tz_card, "_subtitle_label", None)
                    if sub is not None:
                        sub.set_text(chosen)
                    ui.info(app, "Fuso horário atualizado", f"Agora o sistema está usando {chosen}.")
                else:
                    ui.error(app, "Não foi possível alterar o fuso", stderr or "Operação cancelada.")

            ui.run_bg(lambda: ui.run(["pkexec", "timedatectl", "set-timezone", chosen], timeout=180), _after)

        apply_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        apply_row.pack_end(ui.button("Aplicar fuso selecionado", _apply_tz, primary=True), False, False, 0)
        content.pack_start(apply_row, False, False, 0)

        box.show_all()

    ui.run_bg(_work, _done)


# --- 5. IDIOMA ---
def build_idioma(app, box):
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    content.pack_start(ui.loading(), False, False, 0)
    box.pack_start(content, False, False, 0)

    def _done(result, err):
        if not ui.alive(box):
            return
        _clear_children(content)
        if err or not result:
            lang, fmt_time, fmt_num, fmt_mon = "pt_BR.UTF-8", "pt_BR.UTF-8", "pt_BR.UTF-8", "pt_BR.UTF-8"
        else:
            lang, fmt_time, fmt_num, fmt_mon = result

        content.pack_start(
            ui.make_card(
                "Idioma de exibição",
                _format_locale_label(lang),
                "preferences-desktop-locale",
            ),
            False, False, 0,
        )
        content.pack_start(
            ui.make_card(
                "Formato de data e hora",
                _format_locale_label(fmt_time),
                "preferences-system-time",
            ),
            False, False, 0,
        )
        content.pack_start(
            ui.make_card(
                "Números e moeda",
                f"Números: {_format_locale_label(fmt_num)} • Moeda: {_format_locale_label(fmt_mon)}",
                "accessories-calculator",
            ),
            False, False, 0,
        )

        def _open_locale(_b):
            if shutil.which("mintlocale"):
                app.launch(["mintlocale"])
            else:
                ui.error(app, "Ferramenta indisponível", "O gerenciador de idiomas não está instalado neste sistema.")

        content.pack_start(
            ui.make_card(
                "Alterar idioma e formatos regionais",
                "Instalar outros idiomas ou ajustar formatos de data, hora e moeda",
                "preferences-desktop-locale",
                right_widget=ui.button("Abrir idiomas", _open_locale, primary=True),
            ),
            False, False, 0,
        )
        content.pack_start(
            ui.make_card(
                "Teclado",
                "Ajustar layout ABNT2 e atalhos",
                "input-keyboard",
                on_click=lambda *_: app.open_subpage("pg_dispositivos", "teclado"),
            ),
            False, False, 0,
        )
        box.show_all()

    ui.run_bg(_read_locale_info, _done)


# --- 6. ACESSIBILIDADE ---
def build_acessibilidade(app, box):
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    content.pack_start(ui.loading(), False, False, 0)
    box.pack_start(content, False, False, 0)

    def _work():
        dpi = str(ui.xget("xsettings", "/Xft/DPI", "96") or "96")
        if dpi not in {k for k, _ in DPI_OPTIONS}:
            try:
                di = int(dpi)
                dpi = min((k for k, _ in DPI_OPTIONS), key=lambda x: abs(int(x) - di))
            except ValueError:
                dpi = "96"
        try:
            cursor_size = int(ui.xget("xsettings", "/Gtk/CursorThemeSize", "24") or 24)
        except ValueError:
            cursor_size = 24
        zoom_on = str(ui.xget("xfwm4", "/general/zoom_desktop", "true")).lower() == "true"
        cur_theme = ui.xget("xsettings", "/Net/ThemeName", "Win11-Light") or "Win11-Light"
        hc_available = os.path.isdir("/usr/share/themes/HighContrast")
        return dpi, cursor_size, zoom_on, cur_theme, hc_available

    def _done(result, err):
        if not ui.alive(box):
            return
        _clear_children(content)
        if err or not result:
            content.pack_start(ui.make_card("Acessibilidade", "Não foi possível carregar as opções."), False, False, 0)
            box.show_all()
            return
        dpi, cursor_size, zoom_on, cur_theme, hc_available = result

        content.pack_start(
            ui.combo_row(
                "Tamanho do texto",
                "Aumenta a legibilidade em todas as janelas",
                "format-text-larger",
                DPI_OPTIONS,
                dpi,
                lambda v: ui.xset("xsettings", "/Xft/DPI", "int", str(int(v))),
            ),
            False, False, 0,
        )
        content.pack_start(
            ui.slider_row(
                "Tamanho do ponteiro do mouse",
                "Facilita localizar o cursor na tela",
                "input-mouse",
                max(16, min(48, cursor_size)),
                16,
                48,
                2,
                lambda v: ui.xset("xsettings", "/Gtk/CursorThemeSize", "int", str(int(v))),
            ),
            False, False, 0,
        )
        content.pack_start(
            ui.switch_row(
                "Lupa da tela",
                "Segure a tecla Alt e gire a roda do mouse para dar zoom",
                "zoom-in",
                zoom_on,
                lambda val: ui.xset("xfwm4", "/general/zoom_desktop", "bool", bool(val)),
            ),
            False, False, 0,
        )

        if hc_available:
            def _toggle_hc(val):
                if val:
                    cur = ui.xget("xsettings", "/Net/ThemeName", "Win11-Light") or "Win11-Light"
                    if cur != "HighContrast":
                        try:
                            os.makedirs(STATE_DIR, exist_ok=True)
                            with open(PREV_THEME_PATH, "w", encoding="utf-8") as f:
                                f.write(cur)
                        except OSError:
                            pass
                    return ui.xset("xsettings", "/Net/ThemeName", "string", "HighContrast")
                prev = "Win11-Light"
                if os.path.isfile(PREV_THEME_PATH):
                    try:
                        with open(PREV_THEME_PATH, "r", encoding="utf-8") as f:
                            saved = f.read().strip()
                        if saved:
                            prev = saved
                    except OSError:
                        pass
                return ui.xset("xsettings", "/Net/ThemeName", "string", prev)

            content.pack_start(
                ui.switch_row(
                    "Alto contraste",
                    "Aumenta o contraste de cores para facilitar a leitura",
                    "preferences-desktop-accessibility",
                    cur_theme == "HighContrast",
                    _toggle_hc,
                ),
                False, False, 0,
            )
        else:
            content.pack_start(
                ui.make_card(
                    "Alto contraste",
                    "Tema de alto contraste não está instalado neste sistema.",
                    "preferences-desktop-accessibility",
                ),
                False, False, 0,
            )

        def _open_keyboard(_b):
            if shutil.which("onboard"):
                app.launch(["onboard"])
            else:
                ui.error(app, "Teclado virtual indisponível", "O teclado na tela não está instalado neste sistema.")

        content.pack_start(
            ui.make_card(
                "Teclado virtual",
                "Abre um teclado na tela para digitar usando o mouse",
                "input-keyboard",
                right_widget=ui.button("Abrir teclado", _open_keyboard),
            ),
            False, False, 0,
        )
        box.show_all()

    ui.run_bg(_work, _done)


# --- 7. ATUALIZAÇÕES ---
def build_atualizacoes(app, box):
    state = {"updates": [], "busy": False}

    status_card = ui.make_card(
        "Status das atualizações",
        f"Última verificação: {_load_last_update_check()}",
        "system-software-update",
    )
    box.pack_start(status_card, False, False, 0)

    progress_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    pbar = Gtk.ProgressBar()
    pbar.set_show_text(True)
    pbar.set_text("")
    progress_box.pack_start(pbar, False, False, 0)
    progress_box.set_no_show_all(True)
    progress_box.hide()
    box.pack_start(progress_box, False, False, 0)

    result_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    box.pack_start(result_box, False, False, 0)

    def _show_last_result():
        if not ui.alive(box):
            return
        _clear_children(result_box)
        res = _UPDATE_STATE.get("result")
        if not res:
            return
        kind, title, msg = res
        icon = "emblem-ok-symbolic" if kind == "ok" else "dialog-warning"
        result_box.pack_start(ui.make_card(title, msg, icon), False, False, 0)
        result_box.show_all()

    btn_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    check_btn = ui.button("Verificar atualizações", lambda _b: _check_updates(), primary=True)
    install_btn = ui.button("Instalar tudo", lambda _b: _install_all())
    install_btn.set_sensitive(False)
    btn_bar.pack_start(check_btn, False, False, 0)
    btn_bar.pack_start(install_btn, False, False, 0)
    box.pack_start(btn_bar, False, False, 0)

    box.pack_start(ui.section("Atualizações disponíveis"), False, False, 4)
    updates_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    updates_box.pack_start(
        ui.make_card("Clique em Verificar atualizações", "Para consultar se há novidades de segurança ou sistema."),
        False, False, 0,
    )
    box.pack_start(updates_box, False, False, 0)

    box.pack_start(ui.section("Histórico recente"), False, False, 4)
    hist_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    hist_box.pack_start(ui.loading(), False, False, 0)
    box.pack_start(hist_box, False, False, 0)

    def _set_busy(busy, text=""):
        state["busy"] = busy
        check_btn.set_sensitive(not busy)
        install_btn.set_sensitive(not busy and bool(state["updates"]))
        if busy:
            pbar.set_text(text)
            progress_box.show_all()
        else:
            progress_box.hide()

    def _pulse_while_busy():
        if not ui.alive(box):
            return False
        if not (_UPDATE_STATE["checking"] or _UPDATE_STATE["installing"]):
            if state["busy"]:
                _set_busy(False)
                if _UPDATE_STATE.get("result"):
                    _show_last_result()
            return False
        if _UPDATE_STATE["installing"] and _UPDATE_STATE["text"]:
            pbar.set_text(_UPDATE_STATE["text"])
        pbar.pulse()
        return True

    if _UPDATE_STATE["installing"]:
        _set_busy(True, _UPDATE_STATE["text"] or "Instalação em andamento...")
        GLib.timeout_add(200, _pulse_while_busy)
    elif _UPDATE_STATE["checking"]:
        _set_busy(True, "Verificando atualizações...")
        GLib.timeout_add(180, _pulse_while_busy)
    elif _UPDATE_STATE.get("result"):
        _show_last_result()

    def _render_updates():
        if not ui.alive(box):
            return
        _clear_children(updates_box)
        if not state["updates"]:
            updates_box.pack_start(
                ui.make_card("Tudo atualizado", "Nenhuma atualização pendente encontrada."),
                False, False, 0,
            )
            install_btn.set_sensitive(False)
        else:
            for item in state["updates"][:40]:
                updates_box.pack_start(
                    ui.make_card(
                        item["pkg"],
                        item["version"] or "Atualização disponível",
                        "package-x-generic",
                    ),
                    False, False, 0,
                )
            install_btn.set_sensitive(True)
        box.show_all()

    def _check_updates():
        if state["busy"] or _UPDATE_STATE["checking"] or _UPDATE_STATE["installing"]:
            return
        _UPDATE_STATE["checking"] = True
        _set_busy(True, "Verificando atualizações...")
        GLib.timeout_add(180, _pulse_while_busy)

        def _work():
            try:
                rc1, out1 = tarefa_longa.executar(["pkexec", "/usr/bin/mint-refresh-cache"])
                if rc1 in (126, 127):
                    return None, "Verificação cancelada ou sem permissão de administrador."
                if rc1 != 0:
                    return None, (out1 or "").strip()[-300:] or "Não foi possível atualizar a lista de pacotes."
                error_lines = [ln.strip() for ln in (out1 or "").splitlines() if "Error:" in ln]
                if error_lines:
                    return None, error_lines[-1]
                rc2, out2, err2 = ui.run(["mintupdate-cli", "list"], timeout=60)
                if rc2 != 0:
                    return None, err2 or "Não foi possível listar as atualizações."
                ts = _save_last_update_check()
                return (_parse_mintupdate_list(out2), ts), None
            finally:
                _UPDATE_STATE["checking"] = False

        def _done(result, err):
            if not ui.alive(box):
                return
            _set_busy(False)
            if err or not result:
                ui.error(app, "Falha ao verificar atualizações", str(err or "Tente novamente."))
                return
            payload, perr = result
            if perr:
                ui.error(app, "Falha ao verificar atualizações", perr)
                return
            items, ts = payload
            state["updates"] = items
            sub = getattr(status_card, "_subtitle_label", None)
            if sub is not None:
                sub.set_text(f"Última verificação: {ts} • {len(items)} pendente(s)")
            _render_updates()

        ui.run_bg(_work, _done)

    def _install_all():
        if state["busy"] or _UPDATE_STATE["installing"] or not state["updates"]:
            return
        if not ui.confirm(
            app,
            "Instalar atualizações",
            f"Deseja instalar {len(state['updates'])} atualização(ões) agora? A senha de administrador será solicitada.",
            ok="Instalar tudo",
        ):
            return
        _UPDATE_STATE["installing"] = True
        _UPDATE_STATE["text"] = "Preparando instalação..."
        _UPDATE_STATE["result"] = None
        _clear_children(result_box)
        _set_busy(True, _UPDATE_STATE["text"])
        GLib.timeout_add(200, _pulse_while_busy)

        def _work():
            last_line = ""
            last_error_line = ""
            inactivity_limit = 20 * 60
            last_activity = [time.monotonic()]
            stop_watch = threading.Event()

            def _watch_inactivity():
                while not stop_watch.wait(5.0):
                    if time.monotonic() - last_activity[0] >= inactivity_limit:
                        # Nunca matar dpkg no meio: avisar e continuar acompanhando
                        warn_msg = "Sem novas mensagens há 20 min, mas a instalação continua em andamento..."
                        _UPDATE_STATE["text"] = warn_msg
                        last_activity[0] = time.monotonic()
                        GLib.idle_add(
                            lambda t=warn_msg: ui.alive(box)
                            and state["busy"]
                            and (pbar.set_text(t), False)[1]
                        )

            def _ao_ler(linha):
                nonlocal last_line, last_error_line
                last_activity[0] = time.monotonic()
                if linha.startswith("E: "):
                    last_error_line = linha
                last_line = linha[:72]
                _UPDATE_STATE["text"] = last_line
                GLib.idle_add(
                    lambda t=last_line: ui.alive(box)
                    and state["busy"]
                    and (pbar.set_text(t), False)[1]
                )

            watcher = threading.Thread(target=_watch_inactivity, daemon=True)
            watcher.start()
            try:
                rc, texto = tarefa_longa.executar(
                    ["pkexec", "mintupdate-cli", "upgrade", "-y", "--keep-configuration"],
                    ao_ler=_ao_ler,
                )
                stop_watch.set()

                if rc in (126, 127):
                    _UPDATE_STATE["result"] = (
                        "error",
                        "Instalação cancelada",
                        "A operação foi cancelada antes de ser concluída.",
                    )
                    return rc, "canceled", None, "A operação foi cancelada antes de ser concluída."

                for raw_line in (texto or "").splitlines():
                    s = raw_line.strip()
                    if s.startswith("E: "):
                        last_error_line = s

                list_rc, list_out, _list_err = ui.run(["mintupdate-cli", "list"], timeout=60)
                remaining = _parse_mintupdate_list(list_out) if list_rc == 0 else None

                audit_rc, audit_out, audit_err = ui.run(["dpkg", "--audit"], timeout=60)
                audit_empty = (
                    audit_rc == 0
                    and not (audit_out or "").strip()
                    and not (audit_err or "").strip()
                )

                ok = (
                    rc == 0
                    and list_rc == 0
                    and not remaining
                    and audit_empty
                    and not last_error_line
                )
                if ok:
                    _UPDATE_STATE["result"] = (
                        "ok",
                        "Atualização concluída",
                        "Todas as atualizações disponíveis foram instaladas.",
                    )
                    return 0, "ok", [], ""

                if last_error_line:
                    detail = last_error_line
                elif remaining:
                    detail = f"{len(remaining)} atualização(ões) ainda pendente(s)."
                elif (audit_out or "").strip():
                    detail = (audit_out or "").strip().splitlines()[0]
                else:
                    detail = last_line or "A operação não foi concluída corretamente."

                _UPDATE_STATE["result"] = (
                    "error",
                    "Algumas atualizações não foram instaladas",
                    detail,
                )
                status = "partial" if remaining else "error"
                return (rc if rc != 0 else 1), status, remaining, detail
            except Exception as e:
                _UPDATE_STATE["result"] = ("error", "Falha ao instalar", str(e))
                raise
            finally:
                stop_watch.set()
                _UPDATE_STATE["installing"] = False
                _UPDATE_STATE["text"] = ""

        def _done(result, err):
            if not ui.alive(box):
                return
            _set_busy(False)
            _show_last_result()
            if err or not result:
                ui.error(app, "Falha ao instalar", str(err or "Tente novamente."))
                return
            _rc, status, remaining, detail = result
            if status == "ok":
                state["updates"] = []
                _render_updates()
                ui.info(app, "Atualização concluída", "Todas as atualizações disponíveis foram instaladas.")
            elif status == "canceled":
                ui.info(app, "Instalação cancelada", detail or "A operação foi cancelada antes de ser concluída.")
            else:
                if remaining is not None:
                    state["updates"] = remaining
                    _render_updates()
                ui.error(
                    app,
                    "Algumas atualizações não foram instaladas",
                    detail or "A operação foi cancelada ou ocorreu um erro.",
                )

        ui.run_bg(_work, _done)

    def _done_hist(entries, err):
        if not ui.alive(box):
            return
        _clear_children(hist_box)
        if err or not entries:
            hist_box.pack_start(
                ui.make_card("Sem histórico recente", "Nenhum registro recente de instalação encontrado."),
                False, False, 0,
            )
        else:
            for date_str, desc in entries:
                hist_box.pack_start(ui.make_card(desc, date_str, "document-open-recent"), False, False, 0)
        box.show_all()

    ui.run_bg(_read_apt_history, _done_hist)


# --- 8. DRIVERS ---
def build_drivers(app, box):
    def _open_drivers(_b):
        if shutil.which("driver-manager"):
            app.launch(["driver-manager"])
        else:
            ui.error(app, "Gerenciador indisponível", "O gerenciador de drivers não está instalado neste sistema.")

    box.pack_start(
        ui.make_card(
            "Drivers de dispositivos",
            "Verifique e instale drivers recomendados para vídeo, Wi-Fi e outros componentes",
            "preferences-system",
            right_widget=ui.button("Abrir drivers", _open_drivers, primary=True),
        ),
        False, False, 0,
    )
    box.pack_start(
        ui.make_card(
            "Dica",
            "A maioria dos dispositivos já funciona automaticamente. Troque um driver apenas se houver necessidade.",
            "dialog-information",
        ),
        False, False, 0,
    )


# --- 9. RECUPERAÇÃO ---
def _importar_ponto_restauracao():
    """Importa ponto_restauracao de ~/.local/share/win11-melhorias ou ../melhorias."""
    import sys
    candidatos = [
        os.path.expanduser("~/.local/share/win11-melhorias"),
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "melhorias")),
    ]
    for pasta in candidatos:
        if os.path.isfile(os.path.join(pasta, "ponto_restauracao.py")) and pasta not in sys.path:
            sys.path.insert(0, pasta)
    try:
        import ponto_restauracao as pr
        return pr
    except Exception:
        return None


def _formatar_diff_programas_ui(diffs):
    linhas = []
    if diffs.get("apt_instalados"):
        nomes = ", ".join(diffs["apt_instalados"][:10])
        extra = f" (+{len(diffs['apt_instalados']) - 10})" if len(diffs["apt_instalados"]) > 10 else ""
        linhas.append(f"• Instalados depois ({len(diffs['apt_instalados'])}): {nomes}{extra}")
    if diffs.get("apt_removidos"):
        nomes = ", ".join(diffs["apt_removidos"][:10])
        extra = f" (+{len(diffs['apt_removidos']) - 10})" if len(diffs["apt_removidos"]) > 10 else ""
        linhas.append(f"• Removidos depois ({len(diffs['apt_removidos'])}): {nomes}{extra}")
    if diffs.get("flatpak_instalados"):
        nomes = ", ".join(diffs["flatpak_instalados"][:6])
        linhas.append(f"• Flatpaks instalados depois ({len(diffs['flatpak_instalados'])}): {nomes}")
    if diffs.get("flatpak_removidos"):
        nomes = ", ".join(diffs["flatpak_removidos"][:6])
        linhas.append(f"• Flatpaks removidos depois ({len(diffs['flatpak_removidos'])}): {nomes}")
    if not linhas:
        return "Nenhuma diferença de programas detectada desde este ponto."
    return "\n".join(linhas)


def build_recuperacao(app, box):
    pr = _importar_ponto_restauracao()

    box.pack_start(ui.section("Pontos de restauração"), False, False, 4)

    pontos_holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

    def _executar_ponto(args, aviso, titulo_erro, ao_concluir=None):
        # Processo separado (tarefa_longa): fechar a janela nao corta no meio.
        # Os botoes ficam desligados e o aviso visivel ate terminar.
        criar_btn.set_sensitive(False)
        pontos_holder.set_sensitive(False)
        espera = ui.loading(aviso)
        pontos_holder.pack_start(espera, False, False, 0)
        pontos_holder.reorder_child(espera, 0)
        espera.show_all()

        def _after(res, err):
            if not ui.alive(box):
                return
            criar_btn.set_sensitive(True)
            pontos_holder.set_sensitive(True)
            rc, texto = res if res else (1, "")
            _recarregar_pontos()
            if err or rc != 0:
                ui.error(app, titulo_erro, str(err or (texto or "").strip()[-400:] or "Tente novamente."))
            elif ao_concluir:
                ao_concluir()

        ui.run_bg(lambda: tarefa_longa.executar(["python3", pr.__file__, *args], manter_idioma=True), _after)

    def _pedir_nome_e_criar(_b):
        if pr is None:
            ui.error(app, "Recurso indisponível", "O módulo ponto_restauracao.py não foi encontrado.")
            return
        dlg = Gtk.Dialog(
            title="Criar ponto de restauração",
            transient_for=app,
            flags=Gtk.DialogFlags.MODAL,
        )
        dlg.add_buttons("Cancelar", Gtk.ResponseType.CANCEL, "Criar ponto", Gtk.ResponseType.OK)
        dlg.set_default_size(380, -1)
        area = dlg.get_content_area()
        area.set_spacing(8)
        area.set_margin_start(16)
        area.set_margin_end(16)
        area.set_margin_top(12)
        area.set_margin_bottom(12)

        info_lbl = Gtk.Label(
            label="Salva apenas configurações do sistema e lista de programas (sem arquivos pessoais).",
            xalign=0,
        )
        info_lbl.set_line_wrap(True)
        info_lbl.get_style_context().add_class("card-subtitle")
        entry = Gtk.Entry()
        entry.set_placeholder_text("Nome do ponto (ex.: Antes de ajustar o painel)")
        entry.set_activates_default(True)
        dlg.set_default_response(Gtk.ResponseType.OK)
        area.pack_start(info_lbl, False, False, 0)
        area.pack_start(entry, False, False, 0)
        dlg.show_all()

        resp = dlg.run()
        nome = entry.get_text().strip()
        dlg.destroy()
        if resp != Gtk.ResponseType.OK:
            return

        _executar_ponto(
            ["criar", f"--descricao={nome or 'Ponto manual'}"],
            "Criando o ponto de restauração...",
            "Não foi possível criar o ponto",
            lambda: ui.info(app, "Ponto criado", f"O ponto \"{nome or 'Ponto manual'}\" foi salvo."),
        )

    def _restaurar_ponto(ponto):
        if pr is None:
            return

        def _calc_diff():
            return pr.diferencas_programas(ponto["id"])

        def _apos_diff(diffs, err):
            if not ui.alive(box):
                return
            if err or diffs is None:
                ui.error(app, "Erro ao verificar ponto", str(err or "Tente novamente."))
                return
            texto_diff = _formatar_diff_programas_ui(diffs)
            msg = (
                f"Ponto selecionado: {ponto['descricao']} ({ponto['data_fmt']})\n\n"
                "Seus arquivos pessoais não são afetados.\n"
                "Um ponto automático \"Antes de restaurar\" será criado antes.\n"
                "Programas não são instalados nem removidos automaticamente.\n\n"
                f"{texto_diff}"
            )
            if not ui.confirm(
                app,
                "Restaurar ponto de configurações",
                msg,
                ok="Restaurar",
                danger=True,
            ):
                return

            _executar_ponto(
                ["restaurar", ponto["id"], "--sim"],
                "Restaurando as configurações. A barra de tarefas some por alguns segundos...",
                "Não foi possível restaurar",
                lambda: ui.info(
                    app,
                    "Configurações restauradas",
                    "O ponto foi restaurado. As configurações anteriores ficaram salvas em \"Antes de restaurar\".",
                ),
            )

        ui.run_bg(_calc_diff, _apos_diff)

    def _apagar_ponto(ponto):
        if pr is None:
            return
        if not ui.confirm(
            app,
            "Apagar ponto de restauração",
            f"Deseja apagar o ponto \"{ponto['descricao']}\" ({ponto['data_fmt']})?",
            ok="Apagar",
            danger=True,
        ):
            return

        _executar_ponto(["apagar", ponto["id"], "--sim"], "Apagando o ponto...", "Não foi possível apagar")

    criar_btn = ui.button("Criar ponto", _pedir_nome_e_criar, primary=True)
    criar_btn.set_sensitive(pr is not None)
    box.pack_start(
        ui.make_card(
            "Pontos leves de configurações",
            "Guarda tema, barra, atalhos e a lista de programas (até 5)",
            "document-save",
            right_widget=criar_btn,
        ),
        False, False, 0,
    )
    box.pack_start(pontos_holder, False, False, 0)

    def _recarregar_pontos():
        if not ui.alive(box):
            return
        _clear_children(pontos_holder)
        if pr is None:
            pontos_holder.pack_start(
                ui.make_card(
                    "Gerenciador não instalado",
                    "Instale as melhorias para criar pontos de restauração leves.",
                    "dialog-information",
                ),
                False, False, 0,
            )
            box.show_all()
            return
        pontos_holder.pack_start(ui.loading("Carregando pontos..."), False, False, 0)
        box.show_all()

        def _done(pontos, err):
            if not ui.alive(box):
                return
            _clear_children(pontos_holder)
            if err:
                pontos_holder.pack_start(
                    ui.make_card("Erro ao listar pontos", str(err), "dialog-warning"),
                    False, False, 0,
                )
            elif not pontos:
                pontos_holder.pack_start(
                    ui.make_card(
                        "Nenhum ponto salvo",
                        "Clique em Criar ponto acima para salvar suas configurações atuais.",
                        "dialog-information",
                    ),
                    False, False, 0,
                )
            else:
                for p in pontos:
                    mb = p["tamanho_bytes"] / (1024 * 1024)
                    sub = f"{p['data_fmt']} • {mb:.1f} MB"
                    if p.get("automatico"):
                        sub += " • Automático"
                    acoes = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                    acoes.pack_start(
                        ui.button("Restaurar", lambda _b, pt=p: _restaurar_ponto(pt)),
                        False, False, 0,
                    )
                    acoes.pack_start(
                        ui.button("Apagar", lambda _b, pt=p: _apagar_ponto(pt), danger=True),
                        False, False, 0,
                    )
                    pontos_holder.pack_start(
                        ui.make_card(p["descricao"], sub, "document-revert", right_widget=acoes),
                        False, False, 0,
                    )
            box.show_all()

        ui.run_bg(pr.listar, _done)

    _recarregar_pontos()

    box.pack_start(ui.section("Cópia completa do sistema (Timeshift)"), False, False, 4)

    def _open_timeshift(_b):
        if shutil.which("timeshift-launcher"):
            app.launch(["timeshift-launcher"])
        elif shutil.which("timeshift-gtk"):
            app.launch(["timeshift-gtk"])
        else:
            ui.error(app, "Ferramenta indisponível", "Os pontos de restauração não estão instalados neste sistema.")

    box.pack_start(
        ui.make_card(
            "Timeshift",
            "Cópia completa: use um disco externo com pelo menos 20 GB",
            "drive-harddisk",
            right_widget=ui.button("Abrir Timeshift", _open_timeshift),
        ),
        False, False, 0,
    )

    snap_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    snap_box.pack_start(ui.loading(), False, False, 0)
    box.pack_start(snap_box, False, False, 0)

    def _done_snaps(result, err):
        if not ui.alive(box):
            return
        _clear_children(snap_box)
        if err or not result:
            snap_box.pack_start(ui.make_card("Não foi possível consultar", "Use o botão acima para ver as cópias."), False, False, 0)
        else:
            status, names = result
            if status == "ok" and names:
                for n in names[:10]:
                    snap_box.pack_start(ui.make_card(n, "Cópia de segurança disponível", "drive-harddisk"), False, False, 0)
            elif status == "permission":
                snap_box.pack_start(
                    ui.make_card(
                        "Acesso protegido",
                        "Clique em Abrir Timeshift acima para visualizar suas cópias com senha.",
                        "changes-prevent",
                    ),
                    False, False, 0,
                )
            else:
                snap_box.pack_start(
                    ui.make_card("Nenhuma cópia encontrada", "Você pode criar uma nova cópia pelo botão acima."),
                    False, False, 0,
                )
        box.show_all()

    ui.run_bg(_list_timeshift_snapshots, _done_snaps)

    box.pack_start(ui.section("Visual do sistema"), False, False, 4)
    if os.path.isfile(RESTAURAR_SCRIPT):
        def _restore_visual(_b):
            if not ui.confirm(
                app,
                "Restaurar visual original",
                "Deseja desfazer as alterações visuais e voltar à aparência anterior? Seus arquivos pessoais não serão apagados.",
                ok="Restaurar visual",
                danger=True,
            ):
                return

            def _after(res, e):
                if not ui.alive(box):
                    return
                if e or not res:
                    ui.error(app, "Erro ao restaurar visual", str(e or "Tente novamente."))
                    return
                rc, texto = res
                if rc == 0:
                    ui.info(app, "Visual restaurado", "A aparência anterior foi restaurada. Pode ser necessário sair e entrar novamente na sessão.")
                else:
                    ui.error(app, "Não foi possível restaurar", (texto or "").strip()[-400:] or "Verifique o script de restauração.")

            # tarefa_longa: fechar a janela no meio nao interrompe a restauracao
            ui.run_bg(lambda: tarefa_longa.executar(["bash", RESTAURAR_SCRIPT, "--sim"], manter_idioma=True), _after)

        box.pack_start(
            ui.make_card(
                "Restaurar visual original",
                "Desfaz a personalização visual sem apagar seus arquivos pessoais",
                "view-refresh",
                right_widget=ui.button("Restaurar visual", _restore_visual, danger=True),
            ),
            False, False, 0,
        )
    else:
        box.pack_start(
            ui.make_card(
                "Restaurar visual original",
                "Nenhum ponto de restauração visual está disponível neste momento.",
                "dialog-information",
            ),
            False, False, 0,
        )


PAGES = {
    "suas_informacoes": ("Suas informações", "Conta local, tipo de conta e foto do perfil", build_suas_informacoes),
    "entrada": ("Opções de entrada", "Alterar senha e informações de login", build_entrada),
    "outros_usuarios": ("Outros usuários", "Ver e adicionar contas locais", build_outros_usuarios),
    "data_hora": ("Data e hora", "Horário automático, ajuste manual e fuso horário", build_data_hora),
    "idioma": ("Idioma e região", "Idioma de exibição e formatos regionais", build_idioma),
    "acessibilidade": ("Acessibilidade", "Tamanho do texto, ponteiro, lupa, contraste e teclado na tela", build_acessibilidade),
    "atualizacoes": ("Atualizações", "Verificar, instalar e acompanhar o histórico", build_atualizacoes),
    "drivers": ("Drivers", "Drivers de vídeo, rede e outros dispositivos", build_drivers),
    "recuperacao": ("Recuperação", "Pontos de restauração e visual original", build_recuperacao),
}
