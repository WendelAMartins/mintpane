#!/usr/bin/env python3
"""
Telas de Personalização para o app Configurações (estilo Windows 11).
Páginas: fundo, cores, temas, barra, iniciar, bloqueio, fontes.
"""
import hashlib
import json
import os
import shutil
import threading
import configparser

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, GdkPixbuf, Pango

import ui
import win11_backend as bk

START_DIR = os.path.expanduser("~/.config/win11-start")
PINNED_PATH = os.path.join(START_DIR, "pinned.json")
START_SETTINGS_PATH = os.path.join(START_DIR, "settings.json")
MAX_PINNED = 18

PANEL_STYLE_OPTIONS = [
    ("5", "Preencher"),
    ("4", "Ajustar"),
    ("3", "Estender"),
    ("2", "Lado a lado"),
    ("1", "Centralizar"),
]

TASKBAR_SIZE_OPTIONS = [
    ("36", "Pequena (36 px)"),
    ("44", "Média (44 px)"),
    ("52", "Grande (52 px)"),
]

TASKBAR_ALIGN_OPTIONS = [
    ("center", "Centro"),
    ("left", "Esquerda"),
]

LOCK_DELAY_OPTIONS = [
    ("0", "Imediatamente"),
    ("5", "5 segundos"),
    ("30", "30 segundos"),
    ("60", "1 minuto"),
    ("300", "5 minutos"),
    ("600", "10 minutos"),
    ("900", "15 minutos"),
    ("1800", "30 minutos"),
    ("3600", "1 hora"),
]

DPI_OPTIONS = [
    ("96", "Padrão (100%)"),
    ("108", "Médio (112%)"),
    ("120", "Grande (125%)"),
    ("132", "Maior (138%)"),
    ("144", "Muito grande (150%)"),
]

_THEME_DIRS = (
    os.path.expanduser("~/.themes"),
    os.path.expanduser("~/.local/share/themes"),
    "/usr/share/themes",
)

_ICON_DIRS = (
    os.path.expanduser("~/.icons"),
    os.path.expanduser("~/.local/share/icons"),
    "/usr/share/icons",
)

_WP_STYLE_MAP = {
    "5": 5,
    "4": 4,
    "3": 3,
    "2": 2,
    "1": 1,
}

_WP_IMAGE_PROPS = ("last-image", "image-path", "last-single-image")


def _atomic_write_json(path, data):
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _get_primary_monitor_name():
    rc, out, _ = ui.run(["xrandr", "--listactivemonitors"])
    if rc == 0:
        for line in out.splitlines()[1:]:
            parts = line.split()
            if parts and "*" in parts[1]:
                return parts[-1]
        for line in out.splitlines()[1:]:
            parts = line.split()
            if parts:
                return parts[-1]
    return None


def _list_backdrop_props():
    rc, out, _ = ui.run(["xfconf-query", "-c", "xfce4-desktop", "-l"])
    if rc != 0:
        return []
    return [p.strip() for p in out.splitlines() if p.strip().startswith("/backdrop/screen0/")]


def _current_monitor_workspace_prefixes():
    props = _list_backdrop_props()
    mon = _get_primary_monitor_name()
    target_token = f"/monitor{mon}/" if mon else None
    prefixes = set()
    all_prefixes = set()
    for p in props:
        if "/workspace" not in p:
            continue
        idx = p.find("/workspace")
        rest = p[idx + len("/workspace"):]
        slash = rest.find("/")
        if slash <= 0:
            continue
        ws_prefix = p[: idx + len("/workspace") + slash]
        all_prefixes.add(ws_prefix)
        if target_token and target_token in ws_prefix:
            prefixes.add(ws_prefix)
    return sorted(prefixes or all_prefixes)


def _apply_wallpaper_current_monitor(img_path):
    if not img_path or not os.path.isfile(img_path):
        return False
    prefixes = _current_monitor_workspace_prefixes()
    if not prefixes:
        return bk.set_wallpaper(img_path)
    props = set(_list_backdrop_props())
    ok = False
    for prefix in prefixes:
        for key in _WP_IMAGE_PROPS:
            prop = f"{prefix}/{key}"
            if prop in props or key == "last-image":
                if ui.xset("xfce4-desktop", prop, "string", img_path):
                    ok = True
    return ok


def _apply_wallpaper_style_current_monitor(style_id):
    if style_id not in _WP_STYLE_MAP:
        return False
    style_val = str(_WP_STYLE_MAP[style_id])
    prefixes = _current_monitor_workspace_prefixes()
    if not prefixes:
        return False
    ok = False
    for prefix in prefixes:
        if ui.xset("xfce4-desktop", f"{prefix}/image-style", "int", style_val):
            ok = True
    return ok


def _get_current_wallpaper_and_style():
    prefixes = _current_monitor_workspace_prefixes()
    wp = ""
    style = "5"
    for prefix in prefixes:
        if not wp:
            val = ui.xget("xfce4-desktop", f"{prefix}/last-image", "")
            if val:
                wp = val
        st = ui.xget("xfce4-desktop", f"{prefix}/image-style", "")
        if str(st) in _WP_STYLE_MAP:
            style = str(st)
    if not wp:
        wp = bk.get_current_wallpaper()
    return wp, style


def _find_theme_dir(theme_name):
    for base in _THEME_DIRS:
        p = os.path.join(base, theme_name)
        if os.path.isdir(p):
            return p
    return None


def _win11_light_has_gtk_dark():
    tdir = _find_theme_dir("Win11-Light")
    if not tdir:
        return False
    candidates = (
        os.path.join(tdir, "gtk-3.0", "gtk-dark.css"),
        os.path.join(tdir, "gtk-4.0", "gtk-dark.css"),
        os.path.join(tdir, "gtk-dark.css"),
    )
    return any(os.path.isfile(c) for c in candidates)


def _list_gtk_themes():
    themes = set()
    for base in _THEME_DIRS:
        if not os.path.isdir(base):
            continue
        try:
            for name in os.listdir(base):
                full = os.path.join(base, name)
                if os.path.isdir(os.path.join(full, "gtk-3.0")):
                    themes.add(name)
        except OSError:
            continue
    return sorted(themes, key=str.lower)


def _find_dark_theme(themes):
    preferred = [
        "Win11-Dark",
        "Win11-Dark-compact",
        "Mint-Y-Dark-Blue",
        "Mint-Y-Dark",
        "Adwaita-dark",
    ]
    for name in preferred:
        if name in themes:
            return name
    for name in themes:
        if "dark" in name.lower():
            return name
    return None


def _read_theme_display_name(index_path, fallback):
    cp = configparser.ConfigParser(interpolation=None)
    try:
        cp.read(index_path, encoding="utf-8")
        sec = cp["Icon Theme"]
        return sec.get("Name[pt_BR]") or sec.get("Name[pt]") or sec.get("Name") or fallback
    except Exception:
        return fallback


def _list_icon_and_cursor_themes():
    icons = {}
    cursors = {}
    skip = {"default", "hicolor", "locolor"}
    for base in _ICON_DIRS:
        if not os.path.isdir(base):
            continue
        try:
            entries = os.listdir(base)
        except OSError:
            continue
        for name in entries:
            if name in skip or name.startswith("."):
                continue
            full = os.path.join(base, name)
            if not os.path.isdir(full):
                continue
            idx = os.path.join(full, "index.theme")
            has_cursors = os.path.isdir(os.path.join(full, "cursors"))
            if has_cursors:
                label = _read_theme_display_name(idx, name) if os.path.isfile(idx) else name
                cursors[name] = label
            if os.path.isfile(idx):
                cp = configparser.ConfigParser(interpolation=None)
                try:
                    cp.read(idx, encoding="utf-8")
                    if cp.has_section("Icon Theme") and cp.get("Icon Theme", "Directories", fallback="").strip():
                        icons[name] = _read_theme_display_name(idx, name)
                except Exception:
                    continue
    icon_list = sorted(icons.items(), key=lambda x: x[1].lower())
    cursor_list = sorted(cursors.items(), key=lambda x: x[1].lower())
    return icon_list, cursor_list


def _default_pinned_ids():
    """Mesma lista padrao do menu Iniciar, usada enquanto nada foi personalizado."""
    import ast
    for base in (os.environ.get("WIN11_START_LIB"), os.path.expanduser("~/.local/share/win11-start")):
        try:
            with open(os.path.join(base or "", "win11_start.py"), encoding="utf-8") as f:
                for node in ast.parse(f.read()).body:
                    if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "DEFAULT_PINNED":
                        return [i + ".desktop" for i in ast.literal_eval(node.value)]
        except (OSError, ValueError, SyntaxError):
            continue
    return []


def _load_pinned_ids():
    if not os.path.isfile(PINNED_PATH):
        raw = _default_pinned_ids()
    else:
        raw = []
        try:
            with open(PINNED_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                raw = data
            elif isinstance(data, dict) and isinstance(data.get("pinned"), list):
                raw = data["pinned"]
        except (OSError, ValueError):
            return []
    result = []
    seen = set()
    for x in raw:
        if not isinstance(x, str):
            continue
        item = x.strip()
        if not item:
            continue
        did = item if item.endswith(".desktop") else f"{item}.desktop"
        if did not in seen:
            seen.add(did)
            result.append(did)
    return result


def _load_start_settings():
    if not os.path.isfile(START_SETTINGS_PATH):
        return {"show_recommended": True}
    try:
        with open(START_SETTINGS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return {"show_recommended": bool(data.get("show_recommended", True))}
    except (OSError, ValueError):
        pass
    return {"show_recommended": True}


def _save_start_settings(show_recommended):
    _atomic_write_json(START_SETTINGS_PATH, {"show_recommended": bool(show_recommended)})


def _gsettings_has_schema(schema):
    if not shutil.which("gsettings"):
        return False
    rc, out, _ = ui.run(["gsettings", "list-keys", schema])
    return rc == 0 and bool(out.strip())


def _gsettings_get_bool(schema, key, default=False):
    rc, out, _ = ui.run(["gsettings", "get", schema, key])
    if rc != 0:
        return default
    return out.strip().lower() == "true"


def _gsettings_get_uint(schema, key, default=0):
    rc, out, _ = ui.run(["gsettings", "get", schema, key])
    if rc != 0:
        return default
    parts = out.strip().split()
    for part in reversed(parts):
        try:
            return int(part)
        except ValueError:
            continue
    return default


def _gsettings_set(schema, key, value):
    rc, _, _ = ui.run(["gsettings", "set", schema, key, str(value)])
    return rc == 0


def _clear_children(container):
    for child in container.get_children():
        container.remove(child)


def _safe_app_icon(icon_value, size=22):
    if icon_value and os.path.isabs(icon_value) and os.path.isfile(icon_value):
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(icon_value, size, size, True)
            return Gtk.Image.new_from_pixbuf(pb)
        except Exception:
            pass
    img = Gtk.Image.new_from_icon_name(icon_value or "application-x-executable", Gtk.IconSize.MENU)
    img.set_pixel_size(size)
    return img


def _miniatura_fundo(path):
    """Miniatura 148x86 guardada em disco: abrir a foto inteira toda vez custa tempo e memória."""
    pasta = os.path.join(GLib.get_user_cache_dir(), "win11-settings", "fundos")
    chave = hashlib.sha1(f"{path}|{os.path.getmtime(path)}".encode()).hexdigest()
    arq = os.path.join(pasta, chave + ".png")
    if os.path.isfile(arq):
        try:
            return GdkPixbuf.Pixbuf.new_from_file(arq)
        except GLib.Error:
            pass
    pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 148, 86, True)
    try:
        os.makedirs(pasta, exist_ok=True)
        tmp = f"{arq}.{threading.get_ident()}.tmp"  # duas aberturas seguidas nao gravam no mesmo arquivo
        pb.savev(tmp, "png", [], [])
        os.replace(tmp, arq)
    except (OSError, GLib.Error):
        pass
    return pb


# --- 1. TELA DE FUNDO ---
def build_fundo(app, box):
    cur_card = ui.make_card(
        "Imagem atual",
        "Carregando...",
        "preferences-desktop-wallpaper",
    )
    box.pack_start(cur_card, False, False, 0)

    def _on_browse(_btn):
        dlg = Gtk.FileChooserDialog(
            title="Escolher imagem para a tela de fundo",
            transient_for=app,
            action=Gtk.FileChooserAction.OPEN,
        )
        dlg.add_buttons(
            "Cancelar", Gtk.ResponseType.CANCEL,
            "Escolher", Gtk.ResponseType.OK,
        )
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

        def _done(ok, err):
            if not ui.alive(box):
                return
            if ok and not err:
                sub = getattr(cur_card, "_subtitle_label", None)
                if sub is not None:
                    sub.set_text(os.path.basename(chosen))
            else:
                ui.error(app, "Não foi possível aplicar a imagem", str(err or "Arquivo inválido."))

        ui.run_bg(lambda: _apply_wallpaper_current_monitor(chosen), _done)

    browse_row = ui.make_card(
        "Escolher uma foto",
        "Use uma imagem salva no seu computador",
        "image-x-generic",
        right_widget=ui.button("Procurar foto", _on_browse, primary=True),
    )
    box.pack_start(browse_row, False, False, 0)

    style_holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    box.pack_start(style_holder, False, False, 0)

    box.pack_start(ui.section("Imagens recentes e disponíveis"), False, False, 4)
    gallery_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    gallery_box.pack_start(ui.loading(), False, False, 0)
    box.pack_start(gallery_box, False, False, 0)

    def _work():
        cur_wp, cur_style = _get_current_wallpaper_and_style()
        thumbs = []
        for path in bk.get_wallpapers()[:16]:
            try:
                pb = _miniatura_fundo(path)
                thumbs.append((path, pb))
            except Exception:
                continue
        return cur_wp, cur_style, thumbs

    def _done(result, err):
        if not ui.alive(box):
            return
        _clear_children(gallery_box)
        _clear_children(style_holder)
        if err or not result:
            gallery_box.pack_start(
                ui.make_card("Sem imagens encontradas", "Use o botão acima para escolher uma foto."),
                False, False, 0,
            )
            box.show_all()
            return
        cur_wp, cur_style, thumbs = result
        sub = getattr(cur_card, "_subtitle_label", None)
        if sub is not None:
            sub.set_text(os.path.basename(cur_wp) if cur_wp else "Padrão do sistema")

        style_holder.pack_start(
            ui.combo_row(
                "Ajuste",
                "Como a imagem se encaixa na tela",
                "zoom-fit-best",
                PANEL_STYLE_OPTIONS,
                cur_style,
                _apply_wallpaper_style_current_monitor,
            ),
            False, False, 0,
        )

        if not thumbs:
            gallery_box.pack_start(
                ui.make_card("Nenhuma imagem na galeria", "Clique em Procurar foto para escolher uma."),
                False, False, 0,
            )
            box.show_all()
            return

        flow = Gtk.FlowBox()
        flow.set_max_children_per_line(4)
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_row_spacing(8)
        flow.set_column_spacing(8)
        for path, pb in thumbs:
            img = Gtk.Image.new_from_pixbuf(pb)
            btn = Gtk.Button()
            btn.get_style_context().add_class("wp-thumb")
            btn.set_image(img)
            btn.set_tooltip_text(os.path.basename(path))

            def _apply(_b, p=path):
                def _applied(ok, e):
                    if not ui.alive(box):
                        return
                    if ok and not e:
                        if sub is not None:
                            sub.set_text(os.path.basename(p))
                    else:
                        ui.error(app, "Não foi possível trocar a imagem", str(e or "Tente novamente."))

                ui.run_bg(lambda: _apply_wallpaper_current_monitor(p), _applied)

            btn.connect("clicked", _apply)
            flow.add(btn)
        gallery_box.pack_start(flow, False, False, 0)
        box.show_all()

    ui.run_bg(_work, _done)


# --- 2. CORES ---
def build_cores(app, box):
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    content.pack_start(ui.loading(), False, False, 0)
    box.pack_start(content, False, False, 0)

    def _work():
        current = ui.xget("xsettings", "/Net/ThemeName", "Win11-Light") or "Win11-Light"
        themes = _list_gtk_themes()
        dark_theme = _find_dark_theme(themes)
        light_theme = "Win11-Light" if "Win11-Light" in themes else current
        return current, dark_theme, light_theme

    def _done(result, err):
        if not ui.alive(box):
            return
        _clear_children(content)
        if err or not result:
            content.pack_start(ui.make_card("Aparência", "Não foi possível ler o modo atual."), False, False, 0)
            box.show_all()
            return
        current, dark_theme, light_theme = result
        is_dark = "dark" in current.lower()

        import tema_ui
        prefs = tema_ui.carregar()
        if dark_theme:
            options = [("light", "Claro"), ("dark", "Escuro")]
            active_id = "dark" if is_dark else "light"

            def _change_mode(mode_id):
                target = dark_theme if mode_id == "dark" else light_theme
                tema_ui.salvar(modo="escuro" if mode_id == "dark" else "claro")
                return ui.xset("xsettings", "/Net/ThemeName", "string", target)

            content.pack_start(
                ui.combo_row(
                    "Escolher o modo",
                    "Alterne entre a aparência clara e escura das janelas",
                    "preferences-desktop-theme",
                    options,
                    active_id,
                    _change_mode,
                ),
                False, False, 0,
            )
        else:
            def _change_mode_app(mode_id):
                tema_ui.salvar(modo="escuro" if mode_id == "dark" else "claro")
                return True

            content.pack_start(
                ui.combo_row(
                    "Escolher o modo",
                    "Aplica nos apps do MintPane (reabra para atualizar)",
                    "preferences-desktop-theme",
                    [("light", "Claro"), ("dark", "Escuro")],
                    "dark" if prefs["modo"] == "escuro" else "light",
                    _change_mode_app,
                ),
                False, False, 0,
            )

        def _change_accent(cor_hex):
            tema_ui.salvar(cor_destaque=cor_hex)
            return True

        content.pack_start(
            ui.combo_row(
                "Cor de destaque",
                "Aplicada aos controles e destaques (reabra o app para atualizar)",
                "preferences-desktop-color",
                tema_ui.CORES_DESTAQUE,
                prefs["cor_destaque"],
                _change_accent,
            ),
            False, False, 0,
        )
        content.pack_start(
            ui.make_card(
                "Tema atual das janelas",
                current,
                "preferences-desktop-appearance",
            ),
            False, False, 0,
        )
        content.pack_start(ui.section("Configurações relacionadas"), False, False, 4)
        content.pack_start(
            ui.make_card(
                "Temas",
                "Ícones e estilo do ponteiro do mouse",
                "preferences-desktop-icons",
                on_click=lambda *_: app.open_subpage("pg_pessoal", "temas"),
            ),
            False, False, 0,
        )
        content.pack_start(
            ui.make_card(
                "Tela de fundo",
                "Imagem e ajuste da área de trabalho",
                "preferences-desktop-wallpaper",
                on_click=lambda *_: app.open_subpage("pg_pessoal", "fundo"),
            ),
            False, False, 0,
        )
        box.show_all()

    ui.run_bg(_work, _done)


# --- 3. TEMAS ---
def build_temas(app, box):
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    content.pack_start(ui.loading(), False, False, 0)
    box.pack_start(content, False, False, 0)

    def _work():
        icon_list, cursor_list = _list_icon_and_cursor_themes()
        cur_icon = ui.xget("xsettings", "/Net/IconThemeName", "") or ""
        cur_cursor = ui.xget("xsettings", "/Gtk/CursorThemeName", "") or ""
        try:
            cur_size = int(ui.xget("xsettings", "/Gtk/CursorThemeSize", "24") or 24)
        except ValueError:
            cur_size = 24
        return icon_list, cursor_list, cur_icon, cur_cursor, cur_size

    def _done(result, err):
        if not ui.alive(box):
            return
        _clear_children(content)
        if err or not result:
            content.pack_start(ui.make_card("Temas", "Não foi possível carregar os temas instalados."), False, False, 0)
            box.show_all()
            return
        icon_list, cursor_list, cur_icon, cur_cursor, cur_size = result

        if icon_list:
            content.pack_start(
                ui.combo_row(
                    "Ícones",
                    "Conjunto de ícones exibido nas pastas e programas",
                    "preferences-desktop-icons",
                    icon_list,
                    cur_icon,
                    lambda v: ui.xset("xsettings", "/Net/IconThemeName", "string", v),
                ),
                False, False, 0,
            )
        else:
            content.pack_start(
                ui.make_card("Ícones", "Nenhum pacote adicional encontrado."),
                False, False, 0,
            )

        if cursor_list:
            content.pack_start(
                ui.combo_row(
                    "Ponteiro do mouse",
                    "Visual do cursor na tela",
                    "preferences-desktop-peripherals",
                    cursor_list,
                    cur_cursor,
                    lambda v: ui.xset("xsettings", "/Gtk/CursorThemeName", "string", v),
                ),
                False, False, 0,
            )
        else:
            content.pack_start(
                ui.make_card("Ponteiro do mouse", "Nenhum estilo adicional encontrado."),
                False, False, 0,
            )

        content.pack_start(
            ui.slider_row(
                "Tamanho do ponteiro",
                "Ajuste o tamanho do cursor do mouse",
                "input-mouse",
                max(16, min(48, cur_size)),
                16,
                48,
                2,
                lambda v: ui.xset("xsettings", "/Gtk/CursorThemeSize", "int", str(int(v))),
            ),
            False, False, 0,
        )

        content.pack_start(ui.section("Mais personalização"), False, False, 4)
        content.pack_start(
            ui.make_card(
                "Tela de fundo",
                "Trocar o papel de parede",
                "preferences-desktop-wallpaper",
                on_click=lambda *_: app.open_subpage("pg_pessoal", "fundo"),
            ),
            False, False, 0,
        )
        content.pack_start(
            ui.make_card(
                "Cores",
                "Modo claro ou escuro",
                "preferences-desktop-color",
                on_click=lambda *_: app.open_subpage("pg_pessoal", "cores"),
            ),
            False, False, 0,
        )
        content.pack_start(
            ui.make_card(
                "Fontes",
                "Tamanho do texto e fonte do sistema",
                "preferences-desktop-font",
                on_click=lambda *_: app.open_subpage("pg_pessoal", "fontes"),
            ),
            False, False, 0,
        )
        box.show_all()

    ui.run_bg(_work, _done)


def _load_panel_ids():
    """Le IDs dinamicos salvos pelo instalador ou descobre via xfconf-query."""
    ids = {}
    env_path = os.path.expanduser("~/.local/share/win11-backup/painel-ids.env")
    if os.path.isfile(env_path):
        try:
            with open(env_path, "r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if "=" in line:
                        k, v = line.split("=", 1)
                        if v.isdigit():
                            ids[k.strip()] = v.strip()
        except OSError:
            pass

    sep_left = ids.get("ID_SEP_LEFT")
    tasklist = ids.get("ID_TASKLIST")
    if sep_left and tasklist:
        return sep_left, tasklist

    rc, out, _ = ui.run(["xfconf-query", "-c", "xfce4-panel", "-p", "/plugins", "-l", "-v"])
    if rc == 0:
        seps = []
        for line in out.splitlines():
            parts = line.split(None, 1)
            if len(parts) != 2:
                continue
            prop, val = parts[0].strip(), parts[1].strip()
            if prop.startswith("/plugins/plugin-") and prop.count("/") == 2:
                pid = prop.split("plugin-", 1)[1]
                if pid.isdigit():
                    if val == "separator":
                        seps.append(int(pid))
                    elif val == "tasklist" and not tasklist:
                        tasklist = pid
        if not sep_left and seps:
            sep_left = str(sorted(seps)[0])
    return sep_left, tasklist


# --- 4. BARRA DE TAREFAS ---
def build_barra(app, box):
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    content.pack_start(ui.loading(), False, False, 0)
    box.pack_start(content, False, False, 0)

    def _work():
        sep_left_id, tasklist_id = _load_panel_ids()
        autohide = str(ui.xget("xfce4-panel", "/panels/panel-1/autohide-behavior", "0")) != "0"
        size_raw = str(ui.xget("xfce4-panel", "/panels/panel-1/size", "44") or "44")
        if size_raw not in ("36", "44", "52"):
            size_raw = "44"
        if sep_left_id:
            expand_raw = str(ui.xget("xfce4-panel", f"/plugins/plugin-{sep_left_id}/expand", "true")).lower()
            align_id = "center" if expand_raw == "true" else "left"
        else:
            align_id = "left"
        if tasklist_id:
            labels_raw = str(ui.xget("xfce4-panel", f"/plugins/plugin-{tasklist_id}/show-labels", "false")).lower()
            show_labels = labels_raw == "true"
        else:
            show_labels = False
        return sep_left_id, tasklist_id, autohide, size_raw, align_id, show_labels

    def _done(result, err):
        if not ui.alive(box):
            return
        _clear_children(content)
        if err or not result:
            content.pack_start(
                ui.make_card("Barra de tarefas", "Não foi possível ler as opções da barra."),
                False, False, 0,
            )
            box.show_all()
            return
        sep_left_id, tasklist_id, autohide, size_raw, align_id, show_labels = result

        content.pack_start(ui.section("Comportamentos da barra de tarefas"), False, False, 2)
        content.pack_start(
            ui.switch_row(
                "Ocultar automaticamente a barra de tarefas",
                "A barra recolhe quando não está em uso e volta ao mover o mouse para baixo",
                "go-bottom",
                autohide,
                lambda val: ui.xset(
                    "xfce4-panel",
                    "/panels/panel-1/autohide-behavior",
                    "int",
                    "2" if val else "0",
                ),
            ),
            False, False, 0,
        )
        content.pack_start(
            ui.combo_row(
                "Tamanho da barra",
                "Escolha a altura da barra inferior",
                "view-fullscreen",
                TASKBAR_SIZE_OPTIONS,
                size_raw,
                lambda v: ui.xset("xfce4-panel", "/panels/panel-1/size", "int", str(v)),
            ),
            False, False, 0,
        )
        content.pack_start(
            ui.combo_row(
                "Alinhamento da barra de tarefas",
                "Posicione os ícones no centro ou à esquerda",
                "format-justify-center",
                TASKBAR_ALIGN_OPTIONS,
                align_id,
                lambda v: (
                    ui.xset(
                        "xfce4-panel",
                        f"/plugins/plugin-{sep_left_id}/expand",
                        "bool",
                        v == "center",
                    )
                    if sep_left_id
                    else False
                ),
            ),
            False, False, 0,
        )
        content.pack_start(
            ui.switch_row(
                "Mostrar rótulos nos botões da barra",
                "Exibe o nome das janelas abertas ao lado do ícone",
                "view-list-details",
                show_labels,
                lambda val: (
                    ui.xset(
                        "xfce4-panel",
                        f"/plugins/plugin-{tasklist_id}/show-labels",
                        "bool",
                        bool(val),
                    )
                    if tasklist_id
                    else False
                ),
            ),
            False, False, 0,
        )
        box.show_all()

    ui.run_bg(_work, _done)


# --- 5. INICIAR ---
def build_iniciar(app, box):
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    content.pack_start(ui.loading(), False, False, 0)
    box.pack_start(content, False, False, 0)

    state = {"pinned": [], "apps_by_id": {}, "all_apps": [], "query": ""}

    def _save_pinned():
        _atomic_write_json(PINNED_PATH, list(state["pinned"]))

    def _work():
        pinned = _load_pinned_ids()
        apps = bk.get_installed_apps()
        settings = _load_start_settings()
        return pinned, apps, settings["show_recommended"]

    def _render(pinned_box, avail_box):
        if not ui.alive(box):
            return
        _clear_children(pinned_box)
        _clear_children(avail_box)

        if not state["pinned"]:
            pinned_box.pack_start(
                ui.make_card("Nenhum aplicativo fixado", "Escolha aplicativos na lista abaixo para fixar."),
                False, False, 0,
            )
        else:
            for idx, did in enumerate(state["pinned"]):
                info = state["apps_by_id"].get(did, {"id": did, "name": did.replace(".desktop", ""), "comment": "", "icon": "application-x-executable"})
                btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
                up_btn = ui.button("Subir", lambda _b, i=idx: _move(i, -1, pinned_box, avail_box))
                up_btn.set_sensitive(idx > 0)
                dn_btn = ui.button("Descer", lambda _b, i=idx: _move(i, 1, pinned_box, avail_box))
                dn_btn.set_sensitive(idx < len(state["pinned"]) - 1)
                rm_btn = ui.button("Remover", lambda _b, d=did: _unpin(d, pinned_box, avail_box))
                btns.pack_start(up_btn, False, False, 0)
                btns.pack_start(dn_btn, False, False, 0)
                btns.pack_start(rm_btn, False, False, 0)

                card = ui.make_card(
                    info["name"],
                    info.get("comment") or "Fixado no menu Iniciar",
                    None,
                    right_widget=btns,
                )
                row_inner = card.get_child()
                if row_inner is not None:
                    row_inner.pack_start(_safe_app_icon(info.get("icon"), 22), False, False, 0)
                    row_inner.reorder_child(row_inner.get_children()[-1], 0)
                pinned_box.pack_start(card, False, False, 0)

        q = state["query"].strip().lower()
        pinned_set = set(state["pinned"])
        shown = 0
        for info in state["all_apps"]:
            if info["id"] in pinned_set:
                continue
            hay = f"{info['name']} {info.get('comment', '')}".lower()
            if q and q not in hay:
                continue
            btn = ui.button("Fixar", lambda _b, d=info["id"]: _pin(d, pinned_box, avail_box))
            card = ui.make_card(
                info["name"],
                info.get("comment") or info.get("type", "Aplicativo"),
                None,
                right_widget=btn,
            )
            row_inner = card.get_child()
            if row_inner is not None:
                row_inner.pack_start(_safe_app_icon(info.get("icon"), 22), False, False, 0)
                row_inner.reorder_child(row_inner.get_children()[-1], 0)
            avail_box.pack_start(card, False, False, 0)
            shown += 1
            if shown >= 30:
                break

        if shown == 0:
            avail_box.pack_start(
                ui.make_card("Nenhum aplicativo encontrado", "Tente outro termo de busca."),
                False, False, 0,
            )
        box.show_all()

    def _move(idx, delta, pinned_box, avail_box):
        new_idx = idx + delta
        if new_idx < 0 or new_idx >= len(state["pinned"]):
            return
        lst = state["pinned"]
        lst[idx], lst[new_idx] = lst[new_idx], lst[idx]
        try:
            _save_pinned()
        except OSError as e:
            ui.error(app, "Erro ao salvar", str(e))
            return
        _render(pinned_box, avail_box)

    def _unpin(did, pinned_box, avail_box):
        if did in state["pinned"]:
            state["pinned"].remove(did)
        try:
            _save_pinned()
        except OSError as e:
            ui.error(app, "Erro ao salvar", str(e))
            return
        _render(pinned_box, avail_box)

    def _pin(did, pinned_box, avail_box):
        did = did.strip()
        if not did.endswith(".desktop"):
            did = f"{did}.desktop"
        if did not in state["pinned"]:
            if len(state["pinned"]) >= MAX_PINNED:
                ui.info(
                    app,
                    "Limite de fixados atingido",
                    f"Já existem {MAX_PINNED} aplicativos fixados. Remova um aplicativo antes de fixar outro.",
                )
                return
            state["pinned"].append(did)
        try:
            _save_pinned()
        except OSError as e:
            ui.error(app, "Erro ao salvar", str(e))
            return
        _render(pinned_box, avail_box)

    def _done(result, err):
        if not ui.alive(box):
            return
        _clear_children(content)
        if err or not result:
            content.pack_start(ui.make_card("Menu Iniciar", "Não foi possível carregar os aplicativos."), False, False, 0)
            box.show_all()
            return
        pinned, apps, show_rec = result
        state["pinned"] = pinned
        state["all_apps"] = apps
        state["apps_by_id"] = {a["id"]: a for a in apps}

        content.pack_start(
            ui.switch_row(
                "Mostrar itens recomendados",
                "Exibe aplicativos recentes na seção Recomendados do menu Iniciar",
                "document-open-recent",
                show_rec,
                lambda val: (_save_start_settings(val) or True),
            ),
            False, False, 0,
        )

        content.pack_start(ui.section("Aplicativos fixados"), False, False, 4)
        pinned_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        content.pack_start(pinned_box, False, False, 0)

        content.pack_start(ui.section("Adicionar aplicativos"), False, False, 4)
        search = Gtk.SearchEntry()
        search.set_placeholder_text("Buscar aplicativo para fixar")
        content.pack_start(search, False, False, 0)

        avail_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        content.pack_start(avail_box, False, False, 0)

        def _on_search(entry):
            state["query"] = entry.get_text()
            _render(pinned_box, avail_box)

        search.connect("search-changed", _on_search)
        _render(pinned_box, avail_box)

    ui.run_bg(_work, _done)


# --- 6. TELA DE BLOQUEIO ---
def build_bloqueio(app, box):
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    content.pack_start(ui.loading(), False, False, 0)
    box.pack_start(content, False, False, 0)

    schema = "apps.light-locker"

    def _work():
        if not _gsettings_has_schema(schema):
            return None
        lock_suspend = _gsettings_get_bool(schema, "lock-on-suspend", True)
        delay = _gsettings_get_uint(schema, "lock-after-screensaver", 5)
        lock_lid = _gsettings_get_bool(schema, "lock-on-lid", False)
        return lock_suspend, delay, lock_lid

    def _done(result, err):
        if not ui.alive(box):
            return
        _clear_children(content)
        if err or result is None:
            content.pack_start(
                ui.make_card(
                    "Bloqueio de tela indisponível",
                    "As configurações de bloqueio automático não estão instaladas neste sistema.",
                    "system-lock-screen",
                ),
                False, False, 0,
            )
            box.show_all()
            return
        lock_suspend, delay, lock_lid = result
        delay_str = str(delay)
        options = list(LOCK_DELAY_OPTIONS)
        if delay_str not in {k for k, _ in options}:
            options.append((delay_str, f"{delay} segundos"))
            options.sort(key=lambda x: int(x[0]))

        content.pack_start(
            ui.switch_row(
                "Bloquear ao suspender",
                "Pedir senha ao retornar da suspensão",
                "system-suspend",
                lock_suspend,
                lambda val: _gsettings_set(schema, "lock-on-suspend", "true" if val else "false"),
            ),
            False, False, 0,
        )
        content.pack_start(
            ui.switch_row(
                "Bloquear ao fechar a tampa",
                "Pedir senha quando a tampa do notebook for fechada",
                "system-lock-screen",
                lock_lid,
                lambda val: _gsettings_set(schema, "lock-on-lid", "true" if val else "false"),
            ),
            False, False, 0,
        )
        content.pack_start(
            ui.combo_row(
                "Tempo para bloquear",
                "Espera após a proteção de tela antes de pedir a senha",
                "preferences-system-time",
                options,
                delay_str,
                lambda v: _gsettings_set(schema, "lock-after-screensaver", str(int(v))),
            ),
            False, False, 0,
        )

        def _lock_now(_b):
            if shutil.which("light-locker-command"):
                ui.run_bg(lambda: ui.run(["light-locker-command", "-l"]))
            elif shutil.which("xflock4"):
                ui.run_bg(lambda: ui.run(["xflock4"]))
            else:
                ui.error(app, "Não foi possível bloquear", "O bloqueio de tela não está disponível.")

        content.pack_start(
            ui.make_card(
                "Testar bloqueio",
                "Bloqueia a sessão imediatamente",
                "changes-prevent",
                right_widget=ui.button("Bloquear agora", _lock_now),
            ),
            False, False, 0,
        )
        box.show_all()

    ui.run_bg(_work, _done)


# --- 7. FONTES ---
def build_fontes(app, box):
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    content.pack_start(ui.loading(), False, False, 0)
    box.pack_start(content, False, False, 0)

    def _work():
        font_name = ui.xget("xsettings", "/Gtk/FontName", "Sans 10") or "Sans 10"
        dpi_raw = str(ui.xget("xsettings", "/Xft/DPI", "96") or "96")
        if dpi_raw not in {k for k, _ in DPI_OPTIONS}:
            try:
                dpi_int = int(dpi_raw)
                dpi_raw = min((k for k, _ in DPI_OPTIONS), key=lambda x: abs(int(x) - dpi_int))
            except ValueError:
                dpi_raw = "96"
        return font_name, dpi_raw

    def _done(result, err):
        if not ui.alive(box):
            return
        _clear_children(content)
        if err or not result:
            content.pack_start(ui.make_card("Fontes", "Não foi possível ler a fonte atual."), False, False, 0)
            box.show_all()
            return
        font_name, dpi_raw = result

        content.pack_start(
            ui.combo_row(
                "Tamanho do texto",
                "Aumenta ou diminui o texto das janelas e menus",
                "format-text-larger",
                DPI_OPTIONS,
                dpi_raw,
                lambda v: ui.xset("xsettings", "/Xft/DPI", "int", str(int(v))),
            ),
            False, False, 0,
        )

        font_btn = Gtk.FontButton()
        font_btn.set_font(font_name)
        font_btn.set_use_font(True)
        font_btn.set_use_size(True)
        font_btn.set_title("Escolher fonte do sistema")

        def _apply_font(_b):
            chosen = font_btn.get_font()
            if not chosen:
                return
            ui.run_bg(
                lambda: ui.xset("xsettings", "/Gtk/FontName", "string", chosen),
                lambda ok, e: (
                    ui.alive(box)
                    and (
                        ui.info(app, "Fonte atualizada", "A nova fonte será aplicada às janelas abertas em seguida.")
                        if ok and not e
                        else ui.error(app, "Não foi possível alterar a fonte", str(e or "Tente novamente."))
                    )
                ),
            )

        ctrl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        ctrl.pack_start(font_btn, False, False, 0)
        ctrl.pack_start(ui.button("Aplicar", _apply_font, primary=True), False, False, 0)

        content.pack_start(
            ui.make_card(
                "Fonte do sistema",
                f"Atual: {font_name}",
                "preferences-desktop-font",
                right_widget=ctrl,
            ),
            False, False, 0,
        )

        preview = Gtk.Label(
            label="A rápida raposa marrom salta sobre o cão preguiçoso. 0123456789",
            xalign=0,
        )
        preview.set_line_wrap(True)
        preview.get_style_context().add_class("card-subtitle")
        content.pack_start(ui.section("Pré-visualização"), False, False, 4)
        pcard = ui.make_card("Texto de exemplo", "", None)
        inner = pcard.get_child()
        if inner is not None:
            for ch in inner.get_children():
                if isinstance(ch, Gtk.Box):
                    ch.pack_start(preview, False, False, 2)
                    break
        content.pack_start(pcard, False, False, 0)
        box.show_all()

    ui.run_bg(_work, _done)


PAGES = {
    "fundo": ("Tela de fundo", "Escolha a imagem e o ajuste da área de trabalho", build_fundo),
    "cores": ("Cores", "Modo claro ou escuro e cor de destaque", build_cores),
    "temas": ("Temas", "Ícones e ponteiro do mouse", build_temas),
    "barra": ("Barra de tarefas", "Tamanho, alinhamento, ocultamento e rótulos", build_barra),
    "iniciar": ("Iniciar", "Aplicativos fixados e recomendações", build_iniciar),
    "bloqueio": ("Tela de bloqueio", "Bloqueio automático e tempo de espera", build_bloqueio),
    "fontes": ("Fontes", "Tamanho do texto e fonte do sistema", build_fontes),
}
