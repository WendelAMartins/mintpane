#!/usr/bin/env python3
"""
Remoção segura de aplicativos compartilhada entre Configurações e Programas e Recursos.
Simula a remoção com `apt-get -s remove` (LC_ALL=C) e bloqueia se atingir pacotes essenciais.
"""
import os
import sys
import re
import threading
import subprocess
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib

import tarefa_longa


_PKG_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9+._:-]*$")
_EM_ANDAMENTO = False


def em_andamento():
    """Retorna True se houver uma desinstalação em andamento."""
    return _EM_ANDAMENTO

_ESSENTIAL_EXACT = {
    "timeshift",
    "apt",
    "apt-utils",
    "dpkg",
    "sudo",
    "bash",
    "coreutils",
    "dash",
    "login",
    "passwd",
    "mount",
    "util-linux",
    "findutils",
    "grep",
    "sed",
    "base-files",
    "mintinstall",
    "mintupdate",
    "mintsources",
    "mintsystem",
    "mint-common",
    "mint-artwork",
    "lightdm",
    "lightdm-gtk-greeter",
    "dbus",
    "udev",
    "init",
    "polkitd",
    "policykit-1",
    "pkexec",
    "xfdesktop4",
    "xfwm4",
    "xfconf",
    "exo-utils",
    "garcon",
    "gvfs",
    "pulseaudio",
    "pipewire",
    "xserver-xorg",
    "xserver-xorg-core",
    "ubuntu-minimal",
    "grub-common",
    "grub2-common",
    "linux-image-generic",
}

_ESSENTIAL_PREFIXES = (
    "mint-meta",
    "xfce4",
    "thunar",
    "xorg",
    "xserver-xorg",
    "network-manager",
    "python3",
    "libc",
    "systemd",
    "libgtk-3",
    "libglib2",
    "libdbus",
    "libxfce4",
    "libxfconf",
    "libexo",
    "libthunar",
    "gir1.2-gtk",
    "gir1.2-glib",
    "policykit",
    "polkit",
    "lightdm",
)

_ESSENTIAL_DESKTOP_EXACT = {
    "thunar.desktop",
    "thunar-settings.desktop",
    "thunar-bulk-rename.desktop",
    "thunar-volman-settings.desktop",
    "mintinstall.desktop",
    "mintupdate.desktop",
    "mintsources.desktop",
    "mintlocale.desktop",
    "mintdrivers.desktop",
    "mintstick.desktop",
    "mintbackup.desktop",
    "mintreport.desktop",
    "mintdesktop.desktop",
    "mintwelcome.desktop",
    "nm-connection-editor.desktop",
    "lightdm-gtk-greeter-settings.desktop",
    "lightdm-settings.desktop",
    "win11-settings.desktop",
    "win11-programs-features.desktop",
    "win11-explorer.desktop",
    "win11-taskmgr.desktop",
    "system-config-printer.desktop",
    "blueman-manager.desktop",
    "pavucontrol.desktop",
    "xfce4-terminal.desktop",
    "org.gnome.terminal.desktop",
}

_ESSENTIAL_DESKTOP_PREFIXES = (
    "win11-",
    "xfce4-",
    "xfce-",
    "xfdesktop",
    "xfwm4",
    "org.xfce.",
)


def _base_pkg(pkg_name):
    """Remove sufixo de arquitetura (ex.: :amd64) para validação."""
    return (pkg_name or "").strip().lower().split(":", 1)[0]


def is_essential_pkg(pkg_name):
    """Retorna True se o pacote for essencial para o sistema ou interface gráfica."""
    base = _base_pkg(pkg_name)
    if not base:
        return False
    if base in _ESSENTIAL_EXACT:
        return True
    return any(base.startswith(pfx) for pfx in _ESSENTIAL_PREFIXES)


def is_essential_app(app):
    """Retorna True se o aplicativo for conhecido como essencial (ocultar Desinstalar)."""
    if not app:
        return False
    did = (app.get("id") or "").strip().lower()
    if did in _ESSENTIAL_DESKTOP_EXACT:
        return True
    if any(did.startswith(pfx) for pfx in _ESSENTIAL_DESKTOP_PREFIXES):
        return True
    name = (app.get("name") or "").strip().lower()
    if name in ("explorador de arquivos", "gerenciador de aplicativos", "gerenciador de atualizações"):
        return True
    return False


def _run_c(cmd, timeout=30):
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    try:
        r = subprocess.run(
            list(cmd),
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
            shell=False,
        )
        return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        return 1, "", "Tempo esgotado ao executar a operação."
    except FileNotFoundError:
        return 127, "", "Programa necessário não encontrado."
    except Exception as e:
        return 1, "", str(e)


def _show_msg(window, msg_type, title, detail):
    dlg = Gtk.MessageDialog(
        transient_for=window,
        flags=Gtk.DialogFlags.MODAL,
        message_type=msg_type,
        buttons=Gtk.ButtonsType.OK,
        text=title,
    )
    if detail:
        dlg.format_secondary_text(detail)
    dlg.run()
    dlg.destroy()


def _pkg_owns_usr_desktop(pkg_name, app_id):
    """Verifica se `pkg_name` é dono de /usr/share/applications/<app_id>."""
    if not app_id or not pkg_name:
        return False
    usr_path = os.path.join("/usr/share/applications", app_id)
    if not os.path.exists(usr_path):
        return False
    rc, out, _err = _run_c(["dpkg", "-S", usr_path], timeout=10)
    if rc != 0 or not out.strip():
        return False
    first = out.splitlines()[0]
    if ":" not in first:
        return False
    owners = [o.strip() for o in first.split(":", 1)[0].split(",") if o.strip()]
    pkg_base = _base_pkg(pkg_name)
    return any(_base_pkg(o) == pkg_base for o in owners)


def _cleanup_copied_desktop(app_id):
    """
    Apaga ~/.local/share/applications/<app_id> somente se o nome constar em
    copied-desktops.txt e /usr/share/applications/<app_id> já não existir.
    """
    if not app_id:
        return
    usr_path = os.path.join("/usr/share/applications", app_id)
    if os.path.exists(usr_path):
        return
    list_path = os.path.expanduser("~/.local/share/win11-settings/copied-desktops.txt")
    if not os.path.isfile(list_path):
        return
    try:
        with open(list_path, "r", encoding="utf-8", errors="ignore") as f:
            copied = {ln.strip() for ln in f if ln.strip() and not ln.strip().startswith("#")}
    except OSError:
        return
    if app_id not in copied:
        return
    local_path = os.path.join(os.path.expanduser("~/.local/share/applications"), app_id)
    if os.path.isfile(local_path) or os.path.islink(local_path):
        try:
            os.remove(local_path)
        except OSError:
            pass


def _resolve_package(app):
    """Resolve (pkg_name, is_flatpak, is_user_flatpak)."""
    app_type = app.get("type", "")
    app_path = app.get("path", "") or ""
    app_id = app.get("id", "")
    user_fp_dir = os.path.expanduser("~/.local/share/flatpak")

    is_flatpak = (app_type == "Flatpak") or ("/flatpak/exports/" in app_path.lower())
    if is_flatpak:
        pkg = app_id[:-8] if app_id.endswith(".desktop") else app_id
        user_desktop = os.path.join(user_fp_dir, "exports/share/applications", app_id)
        is_user_fp = (user_fp_dir in app_path) or os.path.exists(user_desktop)
        return pkg, True, is_user_fp

    candidates = []
    if app_path and os.path.isfile(app_path):
        candidates.append(app_path)
    usr_path = os.path.join("/usr/share/applications", app_id)
    if os.path.isfile(usr_path) and usr_path not in candidates:
        candidates.append(usr_path)
    for sys_path in candidates:
        rc, out, _err = _run_c(["dpkg", "-S", sys_path], timeout=10)
        if rc == 0 and out.strip():
            first = out.splitlines()[0]
            if ":" in first:
                left = first.split(":", 1)[0].strip()
                # Pode haver múltiplos pacotes separados por vírgula
                pkg = left.split(",", 1)[0].strip()
                return pkg, False, False
    return None, False, False


def _simulate_apt_remove(pkg_name):
    """Executa apt-get -s remove e retorna (rc, pacotes_a_remover, stderr)."""
    rc, out, err = _run_c(["apt-get", "-s", "remove", pkg_name], timeout=30)
    to_remove = []
    if rc == 0:
        in_removed_section = False
        for line in out.splitlines():
            stripped = line.strip()
            if stripped.startswith("Remv "):
                parts = stripped.split()
                if len(parts) >= 2 and parts[1] not in to_remove:
                    to_remove.append(parts[1])
            elif stripped.startswith("The following packages will be REMOVED:"):
                in_removed_section = True
            elif in_removed_section:
                if not stripped or not line.startswith(" "):
                    in_removed_section = False
                else:
                    for token in stripped.split():
                        clean = token.rstrip("*")
                        if clean and clean not in to_remove:
                            to_remove.append(clean)
        if pkg_name not in to_remove and _base_pkg(pkg_name):
            to_remove.insert(0, pkg_name)
    return rc, to_remove, err.strip()


def _confirm_with_list(window, app_name, pkg_name, to_remove, is_flatpak, is_user_fp, custom_note=None):
    dlg = Gtk.Dialog(
        title=f"Desinstalar {app_name}?",
        transient_for=window,
        flags=Gtk.DialogFlags.MODAL | Gtk.DialogFlags.DESTROY_WITH_PARENT,
    )
    dlg.set_default_size(460, 290 if len(to_remove) > 4 else -1)
    dlg.add_button("Cancelar", Gtk.ResponseType.CANCEL)
    rm_btn = dlg.add_button("Desinstalar", Gtk.ResponseType.YES)
    rm_btn.get_style_context().add_class("destructive-action")
    dlg.set_default_response(Gtk.ResponseType.CANCEL)

    area = dlg.get_content_area()
    area.set_spacing(10)
    area.set_margin_start(16)
    area.set_margin_end(16)
    area.set_margin_top(14)
    area.set_margin_bottom(8)

    title_lbl = Gtk.Label(xalign=0)
    title_lbl.set_markup(f"<b>Desinstalar {GLib.markup_escape_text(app_name)}?</b>")
    area.pack_start(title_lbl, False, False, 0)

    if custom_note:
        note = custom_note
    elif is_flatpak:
        note = (
            "Aplicativo Flatpak da sua conta. Não será necessário digitar senha."
            if is_user_fp
            else "Aplicativo Flatpak do sistema. Será solicitada sua senha para remover."
        )
    else:
        note = (
            f"O sistema removerá {len(to_remove)} pacote(s) abaixo. "
            "Será solicitada sua senha para concluir a remoção."
        )
    note_lbl = Gtk.Label(label=note, xalign=0)
    note_lbl.set_line_wrap(True)
    area.pack_start(note_lbl, False, False, 0)

    tv = Gtk.TextView()
    tv.set_editable(False)
    tv.set_cursor_visible(False)
    tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    tv.set_left_margin(8)
    tv.set_right_margin(8)
    tv.set_top_margin(6)
    tv.set_bottom_margin(6)
    items_text = "\n".join(f"• {p}" for p in (to_remove or [pkg_name]))
    tv.get_buffer().set_text(items_text)

    sc = Gtk.ScrolledWindow()
    sc.set_shadow_type(Gtk.ShadowType.ETCHED_IN)
    sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    sc.set_min_content_height(min(180, max(70, 22 * len(to_remove))))
    sc.add(tv)
    area.pack_start(sc, True, True, 0)

    dlg.show_all()
    resp = dlg.run()
    dlg.destroy()
    return resp == Gtk.ResponseType.YES


def _load_programas_windows_module():
    candidates = [
        os.path.expanduser("~/.local/share/win11-programas/app"),
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "winapps")),
    ]
    for d in candidates:
        if os.path.isfile(os.path.join(d, "programas_windows.py")):
            if d not in sys.path:
                sys.path.insert(0, d)
            try:
                import programas_windows
                return programas_windows
            except Exception:
                return None
    return None


def uninstall_app(window, btn, app, on_done=None):
    """
    Fluxo completo de desinstalação segura:
    1) Resolve o pacote em thread;
    2) Para APT, simula com apt-get -s remove (LC_ALL=C) e bloqueia essenciais;
    3) Mostra lista completa e pede confirmação;
    4) Executa remoção (flatpak --user sem pkexec) em thread desabilitando o botão;
    5) Informa sucesso, erro ou cancelamento e chama on_done() para recarregar a lista.
    """
    global _EM_ANDAMENTO
    if _EM_ANDAMENTO or tarefa_longa.ativa():
        _show_msg(
            window,
            Gtk.MessageType.INFO,
            "Operação em andamento",
            "Aguarde a operação atual terminar antes de iniciar outra desinstalação.",
        )
        return

    if is_essential_app(app):
        _show_msg(
            window,
            Gtk.MessageType.WARNING,
            "Aplicativo protegido",
            f"'{app.get('name', 'Este aplicativo')}' faz parte da base do sistema e não pode ser removido por aqui.",
        )
        return

    # Programas do Windows (prefixo Wine)
    if app.get("type") == "Windows":
        app_name = app.get("name", "programa do Windows")
        pw = _load_programas_windows_module()
        if pw is None:
            _show_msg(
                window,
                Gtk.MessageType.ERROR,
                "Suporte a programas do Windows indisponível",
                "Não foi possível carregar o módulo programas_windows.py.",
            )
            return
        confirmed = _confirm_with_list(
            window,
            app_name,
            app.get("id", ""),
            [f"{app_name} (Programa do Windows)"],
            is_flatpak=False,
            is_user_fp=False,
            custom_note="Programa do Windows instalado na sua conta. O desinstalador do próprio programa será aberto.",
        )
        if not confirmed:
            return
        _EM_ANDAMENTO = True
        orig_label = btn.get_label() if btn is not None else "Desinstalar"
        if btn is not None:
            btn.set_sensitive(False)
            btn.set_label("Removendo...")

        def _win_restore():
            if btn is not None and btn.get_parent() is not None:
                btn.set_sensitive(True)
                btn.set_label(orig_label)

        def _win_worker():
            try:
                rc, msg = pw.desinstalar(app.get("id", ""))
            except Exception as e:
                rc, msg = 1, str(e)
            GLib.idle_add(_win_done, rc, msg)

        def _win_done(rc, msg):
            global _EM_ANDAMENTO
            _EM_ANDAMENTO = False
            _win_restore()
            if window is None or not window.get_visible():
                return False
            if rc == 0:
                _show_msg(window, Gtk.MessageType.INFO, "Programa desinstalado", msg or f"'{app_name}' foi removido.")
                if callable(on_done):
                    on_done()
            else:
                _show_msg(window, Gtk.MessageType.ERROR, "Não foi possível desinstalar", msg or "Falha ao remover.")
            return False

        threading.Thread(target=_win_worker, daemon=True).start()
        return

    _EM_ANDAMENTO = True
    orig_label = btn.get_label() if btn is not None else "Desinstalar"
    if btn is not None:
        btn.set_sensitive(False)
        btn.set_label("Verificando...")

    def _restore_btn():
        if btn is not None and btn.get_parent() is not None:
            btn.set_sensitive(True)
            btn.set_label(orig_label)

    def _prepare():
        pkg, is_flatpak, is_user_fp = _resolve_package(app)
        if not pkg or not _PKG_RE.match(pkg):
            return ("not_found", pkg, is_flatpak, is_user_fp, [], "", False)
        if is_flatpak:
            return ("ok", pkg, True, is_user_fp, [pkg], "", False)
        if is_essential_pkg(pkg):
            return ("blocked", pkg, False, False, [pkg], "", False)
        rc, to_remove, err = _simulate_apt_remove(pkg)
        if rc != 0:
            return ("sim_error", pkg, False, False, [], err, False)
        blocked = [p for p in to_remove if is_essential_pkg(p)]
        if blocked:
            return ("blocked", pkg, False, False, blocked, "", False)
        owned_usr_desktop = _pkg_owns_usr_desktop(pkg, app.get("id", ""))
        return ("ok", pkg, False, False, to_remove, "", owned_usr_desktop)

    def _on_prepared(result):
        global _EM_ANDAMENTO
        status, pkg, is_flatpak, is_user_fp, pkg_list, err, owned_usr_desktop = result
        app_name = app.get("name", pkg or "aplicativo")
        if window is None or not window.get_visible():
            _EM_ANDAMENTO = False
            _restore_btn()
            return False

        if status == "not_found":
            _EM_ANDAMENTO = False
            _restore_btn()
            _show_msg(
                window,
                Gtk.MessageType.INFO,
                "Pacote não identificado",
                f"Não foi possível identificar automaticamente o pacote de '{app_name}'. "
                "Use a Loja de Aplicativos para removê-lo com segurança.",
            )
            return False

        if status == "sim_error":
            _EM_ANDAMENTO = False
            _restore_btn()
            _show_msg(
                window,
                Gtk.MessageType.ERROR,
                "Não foi possível verificar a remoção",
                err or "Falha ao simular a remoção do pacote.",
            )
            return False

        if status == "blocked":
            _EM_ANDAMENTO = False
            _restore_btn()
            blocked_str = ", ".join(pkg_list[:12])
            if len(pkg_list) > 12:
                blocked_str += f" e mais {len(pkg_list) - 12}"
            _show_msg(
                window,
                Gtk.MessageType.WARNING,
                "Remoção bloqueada por segurança",
                f"Remover '{app_name}' também removeria componentes essenciais do sistema "
                f"({blocked_str}).\n\nPara evitar que o computador deixe de funcionar corretamente, "
                "esta remoção foi bloqueada.",
            )
            return False

        confirmed = _confirm_with_list(window, app_name, pkg, pkg_list, is_flatpak, is_user_fp)
        if not confirmed:
            _EM_ANDAMENTO = False
            _restore_btn()
            _show_msg(window, Gtk.MessageType.INFO, "Remoção cancelada", f"'{app_name}' continua instalado.")
            return False

        if btn is not None and btn.get_parent() is not None:
            btn.set_label("Removendo...")

        if is_flatpak:
            cmd = (
                ["flatpak", "uninstall", "--user", "-y", pkg]
                if is_user_fp
                else ["pkexec", "flatpak", "uninstall", "-y", pkg]
            )
        else:
            cmd = ["pkexec", "apt-get", "remove", "-y", pkg]

        def _execute():
            try:
                rc, out_exec = tarefa_longa.executar(cmd)
                if rc == 0 and not is_flatpak and owned_usr_desktop:
                    _cleanup_copied_desktop(app.get("id", ""))
                GLib.idle_add(_on_finished, rc, out_exec, out_exec)
            except Exception as e:
                GLib.idle_add(_on_finished, 1, "", str(e))

        def _on_finished(rc, _out, err_exec):
            global _EM_ANDAMENTO
            _EM_ANDAMENTO = False
            _restore_btn()
            if window is None or not window.get_visible():
                return False
            if rc == 0:
                _show_msg(
                    window,
                    Gtk.MessageType.INFO,
                    "Aplicativo desinstalado",
                    f"'{app_name}' foi removido com sucesso.",
                )
                if callable(on_done):
                    on_done()
            else:
                low = (err_exec or "").lower()
                if rc in (126, 127) and ("dismissed" in low or "cancel" in low or "not authorized" in low or not low):
                    _show_msg(
                        window,
                        Gtk.MessageType.INFO,
                        "Remoção cancelada",
                        "A operação foi cancelada antes de ser concluída.",
                    )
                else:
                    _show_msg(
                        window,
                        Gtk.MessageType.ERROR,
                        "Não foi possível desinstalar o aplicativo",
                        err_exec or "Ocorreu um erro ao remover o pacote.",
                    )
            return False

        threading.Thread(target=_execute, daemon=True).start()
        return False

    def _worker():
        try:
            result = _prepare()
        except Exception as e:
            result = ("sim_error", None, False, False, [], str(e), False)
        GLib.idle_add(_on_prepared, result)

    threading.Thread(target=_worker, daemon=True).start()
