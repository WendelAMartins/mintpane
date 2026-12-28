#!/usr/bin/env python3
"""
Programas e Recursos (Windows-style Uninstall / Manage Apps dialog for Linux Mint XFCE)
Lightweight GTK3 app themed with Win11-Light. Usa remover_app para remoção segura.
"""
import os
import sys
import glob
import threading
import configparser
import subprocess
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GdkPixbuf, GLib, Pango

import remover_app
import tarefa_longa
import win11_backend


CSS = b"""
window.win11-programs {
    background-color: #f3f3f3;
}
.programs-title {
    font-size: 24px;
    font-weight: 600;
    color: #1f1f1f;
}
.programs-subtitle {
    font-size: 13px;
    color: #5f5f5f;
}
scrolledwindow.programs-scroll,
scrolledwindow.programs-scroll > viewport,
list.programs-list {
    background-color: #f3f3f3;
    background-image: none;
    border: none;
}
list.programs-list row.program-row {
    background-color: #ffffff;
    border: 1px solid #e5e5e5;
    border-radius: 4px;
    margin-bottom: 6px;
    padding: 2px;
}
list.programs-list row.program-row:hover {
    background-color: #f9f9f9;
    border-color: #d6d6d6;
}
button.programs-btn {
    background-color: #ffffff;
    background-image: none;
    border: 1px solid #d4d4d4;
    border-radius: 4px;
    padding: 5px 12px;
    color: #1f1f1f;
    box-shadow: none;
}
button.programs-btn:hover {
    background-color: #eaeaea;
    border-color: #0067c0;
}
"""


def _load_programas_windows_module():
    """Importa winapps/programas_windows.py se disponivel (instalado ou no repo)."""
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


def load_installed_apps():
    """Collect user-visible desktop applications from system and user dirs."""
    apps = {}
    search_dirs = [
        "/usr/share/applications",
        os.path.expanduser("~/.local/share/applications"),
        "/var/lib/flatpak/exports/share/applications",
        os.path.expanduser("~/.local/share/flatpak/exports/share/applications"),
    ]
    for d in search_dirs:
        if not os.path.isdir(d):
            continue
        for path in sorted(glob.glob(os.path.join(d, "*.desktop"))):
            desktop_id = os.path.basename(path)
            cp = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                cp.read(path, encoding="utf-8")
                if "Desktop Entry" not in cp:
                    continue
                sec = cp["Desktop Entry"]
                if sec.get("Type", "") != "Application":
                    continue
                if sec.get("NoDisplay", "false").lower() == "true":
                    apps.pop(desktop_id, None)
                    continue
                if sec.get("Hidden", "false").lower() == "true":
                    apps.pop(desktop_id, None)
                    continue
                if not win11_backend._desktop_exec_exists(sec, "flatpak" in path or "snap" in path):
                    continue
                name = (
                    sec.get("Name[pt_BR]")
                    or sec.get("Name[pt]")
                    or sec.get("Name")
                    or desktop_id
                )
                comment = (
                    sec.get("Comment[pt_BR]")
                    or sec.get("Comment[pt]")
                    or sec.get("Comment")
                    or ""
                )
                icon = sec.get("Icon", "application-x-executable")
                exec_cmd = sec.get("Exec", "")
                pkg_type = "Flatpak" if "/flatpak/exports/" in path.lower() else "Sistema / APT"
                apps[desktop_id] = {
                    "id": desktop_id,
                    "name": name,
                    "comment": comment,
                    "icon": icon,
                    "path": path,
                    "exec": exec_cmd,
                    "type": pkg_type,
                }
            except Exception:
                continue

    # Integrar programas do Windows instalados no prefixo Wine (sem iniciar o Wine)
    pw = _load_programas_windows_module()
    if pw is not None:
        try:
            for wp in pw.listar():
                detalhes = ["Programa do Windows"]
                if wp.get("editor"):
                    detalhes.append(wp["editor"])
                if wp.get("versao"):
                    detalhes.append(f"v{wp['versao']}")
                if wp.get("tamanho"):
                    detalhes.append(wp["tamanho"])
                apps[wp["id"]] = {
                    "id": wp["id"],
                    "name": wp["nome"],
                    "comment": " • ".join(detalhes),
                    "icon": wp.get("icone") or "application-x-ms-dos-executable",
                    "path": "",
                    "exec": "",
                    "type": "Windows",
                    "win_uninstall": wp.get("desinstalar", ""),
                }
        except Exception:
            pass

    return sorted(apps.values(), key=lambda x: x["name"].lower())


def _safe_icon_image(icon_value, size=32):
    if icon_value and os.path.isabs(icon_value) and os.path.isfile(icon_value):
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(icon_value, size, size, True)
            return Gtk.Image.new_from_pixbuf(pb)
        except Exception:
            pass
    img = Gtk.Image.new_from_icon_name(icon_value or "application-x-executable", Gtk.IconSize.LARGE_TOOLBAR)
    img.set_pixel_size(size)
    return img


class ProgramsWindow(Gtk.Window):
    def __init__(self):
        super().__init__(title="Programas e Recursos")
        self.set_default_size(760, 520)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_icon_name("preferences-system")
        self.get_style_context().add_class("win11-programs")

        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        screen = Gdk.Screen.get_default()
        if screen is not None:
            Gtk.StyleContext.add_provider_for_screen(
                screen,
                provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )

        self.all_apps = []
        self._loaded = False

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add(vbox)

        # Header area
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        header.set_margin_start(18)
        header.set_margin_end(18)
        header.set_margin_top(16)
        header.set_margin_bottom(12)

        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        title = Gtk.Label(label="Programas e Recursos", xalign=0)
        title.get_style_context().add_class("programs-title")
        self.subtitle = Gtk.Label(label="Carregando aplicativos instalados...", xalign=0)
        self.subtitle.get_style_context().add_class("programs-subtitle")
        title_box.pack_start(title, False, False, 0)
        title_box.pack_start(self.subtitle, False, False, 0)
        header.pack_start(title_box, True, True, 0)

        store_btn = Gtk.Button(label="Instalar novos apps (Loja)")
        store_btn.get_style_context().add_class("programs-btn")
        store_btn.connect("clicked", self.on_open_store)
        header.pack_end(store_btn, False, False, 0)

        vbox.pack_start(header, False, False, 0)

        # Search bar
        search_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        search_box.set_margin_start(18)
        search_box.set_margin_end(18)
        search_box.set_margin_bottom(10)

        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text("Pesquisar aplicativos instalados...")
        self.search_entry.connect("search-changed", self.on_search_changed)
        search_box.pack_start(self.search_entry, True, True, 0)
        vbox.pack_start(search_box, False, False, 0)

        # Scrollable list
        scrolled = Gtk.ScrolledWindow()
        scrolled.get_style_context().add_class("programs-scroll")
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_margin_start(18)
        scrolled.set_margin_end(18)
        scrolled.set_margin_bottom(8)

        self.listbox = Gtk.ListBox()
        self.listbox.get_style_context().add_class("programs-list")
        self.listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self.listbox.set_filter_func(self._filter_func)
        scrolled.add(self.listbox)
        vbox.pack_start(scrolled, True, True, 0)

        self.empty_lbl = Gtk.Label(label="Nenhum aplicativo encontrado.", xalign=0.5)
        self.empty_lbl.get_style_context().add_class("programs-subtitle")
        self.empty_lbl.set_margin_bottom(8)
        self.empty_lbl.set_no_show_all(True)
        vbox.pack_start(self.empty_lbl, False, False, 0)

        # Initial loading placeholder
        self._show_status_row("Carregando aplicativos...")

        # Footer info
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        footer.set_margin_start(18)
        footer.set_margin_end(18)
        footer.set_margin_bottom(14)

        hint = Gtk.Label(
            label="Dica: ao clicar em Desinstalar, o sistema verifica se a remoção é segura antes de pedir confirmação.",
            xalign=0,
        )
        hint.set_line_wrap(True)
        hint.get_style_context().add_class("programs-subtitle")
        footer.pack_start(hint, True, True, 0)
        close_btn = Gtk.Button(label="Fechar")
        close_btn.get_style_context().add_class("programs-btn")
        close_btn.connect("clicked", lambda *_: self._try_close())
        footer.pack_end(close_btn, False, False, 0)
        vbox.pack_start(footer, False, False, 0)

        self.connect("delete-event", self._on_delete_event)
        self.reload_apps()

    def _on_delete_event(self, _widget, _event):
        if tarefa_longa.ativa() or remover_app.em_andamento():
            dlg = Gtk.MessageDialog(
                transient_for=self,
                flags=Gtk.DialogFlags.MODAL,
                message_type=Gtk.MessageType.INFO,
                buttons=Gtk.ButtonsType.OK,
                text="Operação em andamento",
            )
            dlg.format_secondary_text("Aguarde: há uma instalação ou remoção em andamento.")
            dlg.run()
            dlg.destroy()
            return True
        return False

    def _try_close(self):
        if not self._on_delete_event(self, None):
            self.destroy()

    def reload_apps(self):
        threading.Thread(target=self._load_apps_worker, daemon=True).start()

    def _load_apps_worker(self):
        apps = load_installed_apps()
        GLib.idle_add(self._on_apps_loaded, apps)

    def _on_apps_loaded(self, apps):
        self.all_apps = apps
        self._loaded = True
        self.subtitle.set_text(
            f"{len(apps)} aplicativos instalados • Selecione um programa para desinstalar"
        )
        self._build_rows()
        return False

    def _show_status_row(self, text):
        for child in self.listbox.get_children():
            self.listbox.remove(child)
            child.destroy()
        row = Gtk.ListBoxRow()
        row.set_activatable(False)
        row.is_status = True
        lbl = Gtk.Label(label=text, xalign=0.5)
        lbl.set_margin_top(24)
        lbl.set_margin_bottom(24)
        lbl.get_style_context().add_class("programs-subtitle")
        row.add(lbl)
        self.listbox.add(row)
        self.listbox.show_all()

    def _build_rows(self):
        for child in self.listbox.get_children():
            self.listbox.remove(child)
            child.destroy()
        if not self.all_apps:
            self._show_status_row("Nenhum aplicativo encontrado.")
            return
        for app in self.all_apps:
            row = Gtk.ListBoxRow()
            row.is_status = False
            row.search_text = f"{app['name']} {app['comment']} {app['id']}".lower()
            row.get_style_context().add_class("program-row")
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            box.set_margin_start(12)
            box.set_margin_end(12)
            box.set_margin_top(8)
            box.set_margin_bottom(8)

            box.pack_start(_safe_icon_image(app["icon"], 32), False, False, 0)

            text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            name_lbl = Gtk.Label(xalign=0)
            name_lbl.set_markup(f"<b>{GLib.markup_escape_text(app['name'])}</b>")
            name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            desc_text = app["comment"] if app["comment"] else app["type"]
            desc_lbl = Gtk.Label(label=desc_text, xalign=0)
            desc_lbl.get_style_context().add_class("programs-subtitle")
            desc_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            text_box.pack_start(name_lbl, False, False, 0)
            text_box.pack_start(desc_lbl, False, False, 0)
            box.pack_start(text_box, True, True, 0)

            if not remover_app.is_essential_app(app):
                rm_btn = Gtk.Button(label="Desinstalar")
                rm_btn.get_style_context().add_class("programs-btn")
                rm_btn.connect(
                    "clicked",
                    lambda b, a=app: remover_app.uninstall_app(self, b, a, on_done=self.reload_apps),
                )
                box.pack_end(rm_btn, False, False, 0)

            row.add(box)
            self.listbox.add(row)
        self.listbox.show_all()
        self._apply_filter()

    def _filter_func(self, row):
        if getattr(row, "is_status", False):
            return True
        q = self.search_entry.get_text().strip().lower()
        if not q:
            return True
        return q in getattr(row, "search_text", "")

    def _apply_filter(self):
        if not self._loaded:
            return
        self.listbox.invalidate_filter()
        any_vis = any(
            not getattr(r, "is_status", False) and self._filter_func(r)
            for r in self.listbox.get_children()
        )
        if any_vis:
            self.empty_lbl.hide()
        else:
            self.empty_lbl.show()

    def on_search_changed(self, _entry):
        self._apply_filter()

    def _show_error(self, title, detail):
        dlg = Gtk.MessageDialog(
            transient_for=self,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.ERROR,
            buttons=Gtk.ButtonsType.OK,
            text=title,
        )
        dlg.format_secondary_text(detail)
        dlg.run()
        dlg.destroy()

    def on_open_store(self, _btn):
        try:
            subprocess.Popen(["mintinstall"], start_new_session=True)
        except (FileNotFoundError, OSError) as e:
            self._show_error("Não foi possível abrir a Loja", str(e))


def main(_argv=None):
    win = ProgramsWindow()
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
