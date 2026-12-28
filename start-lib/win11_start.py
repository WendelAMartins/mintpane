#!/usr/bin/env python3
"""Menu Iniciar estilo Windows 11 para XFCE (leve, sem processo residente)."""

import time

_START_TIME = time.monotonic()

import fcntl
import os
import signal
import sys


BENCH_MODE = "--bench" in sys.argv[1:]
_lock_acquired = False
_lock_file = None
_in_gtk_main = False
_terminate_requested = False


def _runtime_dir() -> str:
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime and os.path.isdir(runtime):
        return runtime
    return "/tmp"


def _runtime_file(name: str) -> str:
    base = _runtime_dir()
    if base == "/tmp":
        return os.path.join(base, f"win11-start-{os.getuid()}.{name}")
    return os.path.join(base, f"win11-start.{name}")


def _pid_file_path() -> str:
    return _runtime_file("pid")


def _focus_close_file_path() -> str:
    return _runtime_file("focus-close")


def _cmdline_argv(pid: int) -> list[str]:
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as fh:
            raw = fh.read()
    except OSError:
        return []
    parts = raw.split(b"\x00")
    if parts and parts[-1] == b"":
        parts.pop()
    return [p.decode("utf-8", errors="ignore") for p in parts]


def _extract_script_arg(argv: list[str]) -> str:
    if not argv:
        return ""
    first_base = os.path.basename(argv[0])
    if first_base.startswith("python"):
        for arg in argv[1:]:
            if arg in ("-c", "-m"):
                return ""
            if arg.startswith("-"):
                continue
            return arg
        return ""
    return argv[0]


def _is_win11_start_pid(pid: int) -> bool:
    if pid <= 0 or pid == os.getpid():
        return False
    other_argv = _cmdline_argv(pid)
    my_argv = _cmdline_argv(os.getpid())
    other_script = _extract_script_arg(other_argv)
    my_script = _extract_script_arg(my_argv)
    if not other_script or not my_script:
        return False
    return os.path.realpath(other_script) == os.path.realpath(my_script)


def _record_focus_close() -> None:
    if BENCH_MODE:
        return
    path = _focus_close_file_path()
    try:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(f"{time.monotonic():.6f}")
    except OSError:
        pass


def _closed_recently_by_focus_loss(window_s: float = 0.350) -> bool:
    path = _focus_close_file_path()
    try:
        with open(path, "r", encoding="utf-8") as fh:
            closed_at = float(fh.read().strip())
    except (OSError, ValueError):
        return False
    try:
        os.unlink(path)
    except OSError:
        pass
    elapsed = time.monotonic() - closed_at
    return 0.0 <= elapsed <= window_s


def _acquire_or_toggle_lock() -> bool:
    """Retorna True se esta instancia deve continuar; False se deve encerrar."""
    global _lock_acquired, _lock_file
    if BENCH_MODE:
        return True
    path = _pid_file_path()
    try:
        fh = open(path, "a+", encoding="utf-8")
    except OSError:
        return True

    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        try:
            fh.seek(0)
            old_pid = int(fh.read().strip())
        except (OSError, ValueError):
            old_pid = 0
        try:
            fh.close()
        except OSError:
            pass
        if old_pid and _is_win11_start_pid(old_pid):
            try:
                os.kill(old_pid, signal.SIGTERM)
            except OSError:
                pass
        return False

    if _closed_recently_by_focus_loss(0.350):
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            fh.close()
        except OSError:
            pass
        return False

    try:
        fh.seek(0)
        fh.truncate()
        fh.write(str(os.getpid()))
        fh.flush()
    except OSError:
        pass
    _lock_file = fh
    _lock_acquired = True
    return True


def _release_lock() -> None:
    global _lock_acquired, _lock_file
    if BENCH_MODE or not _lock_acquired:
        return
    fh = _lock_file
    _lock_file = None
    _lock_acquired = False
    if fh is not None:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            fh.close()
        except OSError:
            pass


def _on_sigterm(*_args) -> None:
    global _terminate_requested
    _terminate_requested = True
    if not _in_gtk_main:
        _release_lock()
        os._exit(0)
    try:
        GLib.idle_add(Gtk.main_quit)
    except Exception:
        _release_lock()
        os._exit(0)


def _process_elapsed_ms() -> float:
    """Tempo em ms desde o inicio do processo via /proc/self/stat."""
    try:
        with open("/proc/self/stat", "r", encoding="ascii") as fh:
            stat_data = fh.read()
        after_comm = stat_data[stat_data.rfind(")") + 2 :].split()
        start_ticks = int(after_comm[19])  # campo 22 (starttime)
        clk_tck = os.sysconf("SC_CLK_TCK")
        start_s = start_ticks / clk_tck
        if hasattr(time, "CLOCK_BOOTTIME"):
            now_s = time.clock_gettime(time.CLOCK_BOOTTIME)
        else:
            with open("/proc/uptime", "r", encoding="ascii") as fh:
                now_s = float(fh.read().split()[0])
        return max(0.0, (now_s - start_s) * 1000.0)
    except (OSError, ValueError, IndexError):
        return (time.monotonic() - _START_TIME) * 1000.0


def _import_gui():
    global Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk as _Gdk
    from gi.repository import GdkPixbuf as _GdkPixbuf
    from gi.repository import Gio as _Gio
    from gi.repository import GLib as _GLib
    from gi.repository import Gtk as _Gtk
    from gi.repository import Pango as _Pango

    Gdk = _Gdk
    GdkPixbuf = _GdkPixbuf
    Gio = _Gio
    GLib = _GLib
    Gtk = _Gtk
    Pango = _Pango


WIN_WIDTH = 600
WIN_HEIGHT = 640
TASKBAR_HEIGHT = 44
TASKBAR_GAP = 10
PIN_COLS = 6
PIN_ROWS = 3
MAX_PINNED = PIN_COLS * PIN_ROWS
MAX_RECENT = 6

CONFIG_DIR = os.path.expanduser("~/.config/win11-start")


def _taskbar_centered() -> bool:
    """Le o alinhamento da barra (mesma chave usada em Configuracoes)."""
    import subprocess
    try:
        r = subprocess.run(
            ["xfconf-query", "-c", "xfce4-panel", "-p", "/plugins/plugin-20/expand"],
            capture_output=True, text=True, timeout=1,
        )
        return r.stdout.strip().lower() != "false"
    except (OSError, subprocess.SubprocessError):
        return True

PINNED_FILE = os.path.join(CONFIG_DIR, "pinned.json")

DEFAULT_PINNED = [
    "google-chrome",
    "firefox",
    "thunar",
    "win11-este-computador",
    "win11-painel-de-controle",
    "libreoffice-writer",
    "libreoffice-calc",
    "org.gnome.Calculator",
    "pix",
    "xfce4-screenshooter",
    "xfce4-taskmanager",
    "mintinstall",
    "win11-programas-e-recursos",
    "org.x.editor",
    "simple-scan",
    "io.github.celluloid_player.Celluloid",
]

# Indice estatico copiado de SUBPAGE_INDEX (settings-lib/app_settings.py)
SETTINGS_INDEX = [
    ("pg_sistema", "tela", "Tela", "resolução monitor brilho hdmi escala orientação"),
    ("pg_sistema", "som", "Som", "volume áudio microfone saída entrada mudo alto-falante"),
    ("pg_sistema", "notificacoes", "Notificações", "alertas avisos não perturbe banner"),
    ("pg_sistema", "energia", "Energia e bateria", "suspender bateria tampa economia energia desligar tela"),
    ("pg_sistema", "armazenamento", "Armazenamento", "disco espaço limpeza lixeira arquivos"),
    ("pg_sistema", "multitarefa", "Multitarefa", "janelas dividir área de trabalho virtual atalhos"),
    ("pg_conta_hora", "recuperacao", "Recuperação", "backup restaurar sistema ponto restauração"),
    ("pg_dispositivos", "bluetooth", "Bluetooth e dispositivos", "parear fone caixa som celular"),
    ("pg_dispositivos", "impressoras", "Impressoras e scanners", "imprimir scanner fila papel"),
    ("pg_dispositivos", "mouse", "Mouse", "ponteiro cursor velocidade botões clique"),
    ("pg_dispositivos", "touchpad", "Touchpad", "toque gestos rolagem notebook"),
    ("pg_dispositivos", "teclado", "Teclado", "abnt2 teclas repetição atalhos"),
    ("pg_dispositivos", "usb", "USB", "pendrive dispositivos conectados portas"),
    ("pg_rede", "wifi", "Wi-Fi", "sem fio redes disponíveis conectar senha"),
    ("pg_rede", "redes_conhecidas", "Gerenciar redes conhecidas", "senhas salvas esquecer rede"),
    ("pg_rede", "propriedades", "Propriedades", "ip dns mac gateway endereço"),
    ("pg_rede", "ethernet", "Ethernet", "cabo rede local lan"),
    ("pg_rede", "aviao", "Modo avião", "desativar rádios sem fio"),
    ("pg_rede", "hotspot", "Hotspot móvel", "compartilhar internet roteador"),
    ("pg_rede", "vpn", "VPN", "rede privada virtual túnel"),
    ("pg_rede", "firewall", "Firewall", "proteção segurança ufw portas"),
    ("pg_rede", "diagnostico", "Diagnóstico de rede", "ping testar conexão internet"),
    ("pg_pessoal", "fundo", "Tela de fundo", "papel de parede foto imagem desktop"),
    ("pg_pessoal", "cores", "Cores", "destaque azul tema claro escuro"),
    ("pg_pessoal", "temas", "Temas", "aparência estilo ícones cursor"),
    ("pg_pessoal", "barra", "Barra de tarefas", "painel ocultar relógio ícones"),
    ("pg_pessoal", "iniciar", "Iniciar", "menu iniciar fixados aplicativos"),
    ("pg_pessoal", "bloqueio", "Tela de bloqueio", "descanso de tela senha bloquear"),
    ("pg_pessoal", "fontes", "Fontes", "letra texto tamanho fonte"),
    ("pg_conta_hora", "suas_informacoes", "Suas informações", "perfil nome foto conta"),
    ("pg_conta_hora", "entrada", "Opções de entrada", "senha alterar bloqueio login"),
    ("pg_conta_hora", "outros_usuarios", "Outros usuários", "família criar adicionar remover conta"),
    ("pg_conta_hora", "data_hora", "Data e hora", "relógio fuso horário automático"),
    ("pg_conta_hora", "idioma", "Idioma e região", "português brasil teclado formato"),
    ("pg_conta_hora", "acessibilidade", "Acessibilidade", "zoom contraste tamanho texto leitor tela"),
    ("pg_conta_hora", "atualizacoes", "Atualizações do sistema", "update segurança pacotes verificar"),
    ("pg_conta_hora", "drivers", "Drivers", "placa de vídeo wifi som hardware"),
]

CSS = b"""
window#win11-start-root {
    background-color: transparent;
}
#win11-start-card {
    background-color: #f3f3f3;
    border: 1px solid #d4d4d4;
    border-radius: 8px;
}
#win11-start-card.no-compositor {
    border-radius: 0px;
}
#start-search {
    background-color: #ffffff;
    border: 1px solid #d0d0d0;
    border-bottom: 2px solid #0067c0;
    border-radius: 4px;
    padding: 7px 12px;
    font-size: 13px;
    color: #1a1a1a;
}
#start-search:focus {
    border-color: #b8b8b8;
    border-bottom: 2px solid #0067c0;
}
#start-search placeholder {
    color: #666666;
    opacity: 1;
}
.section-title {
    font-size: 13px;
    font-weight: 600;
    color: #1a1a1a;
}
.nav-btn {
    background-color: #fbfbfb;
    border: 1px solid #e0e0e0;
    border-radius: 4px;
    padding: 3px 10px;
    font-size: 12px;
    color: #1a1a1a;
}
.nav-btn:hover {
    background-color: #eaeaea;
}
.pin-btn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 6px 2px;
}
.pin-btn:hover {
    background-color: #e6e6e6;
    border-color: #dcdcdc;
}
.pin-label {
    font-size: 10.5px;
    color: #1a1a1a;
}
.recent-btn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 6px 8px;
}
.recent-btn:hover {
    background-color: #e6e6e6;
}
.recent-name {
    font-size: 12px;
    color: #1a1a1a;
}
.recent-sub {
    font-size: 10.5px;
    color: #5f5f5f;
}
.alpha-header {
    font-size: 12px;
    font-weight: 700;
    color: #0067c0;
    padding: 8px 10px 2px 10px;
}
.list-row {
    background-color: transparent;
    border: none;
    border-radius: 5px;
    padding: 5px 8px;
}
.list-row:hover,
.list-row:selected {
    background-color: #e4e4e4;
}
#search-list row:selected {
    background-color: #e0eef9;
}
.result-name {
    font-size: 13px;
    color: #1a1a1a;
}
.result-desc {
    font-size: 11px;
    color: #5f5f5f;
}
#start-footer {
    background-color: #eaeaea;
    border-top: 1px solid #dcdcdc;
    border-bottom-left-radius: 8px;
    border-bottom-right-radius: 8px;
    padding: 8px 20px;
}
#win11-start-card.no-compositor #start-footer {
    border-radius: 0px;
}
.power-btn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 5px;
    padding: 6px 8px;
}
.power-btn:hover {
    background-color: #dcdcdc;
}
.user-name {
    font-size: 12.5px;
    color: #1a1a1a;
}
.empty-hint {
    font-size: 12px;
    color: #666666;
}
scrollbar slider {
    min-width: 5px;
    min-height: 24px;
    border-radius: 3px;
    background-color: #bdbdbd;
}
scrollbar trough {
    background-color: transparent;
}
"""


def _normalize(text: str) -> str:
    if not text:
        return ""
    import unicodedata

    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()


def _desktop_id(raw_id: str) -> str:
    raw = raw_id.strip()
    if not raw.endswith(".desktop"):
        return f"{raw}.desktop"
    return raw


def _short_id(raw_id: str) -> str:
    return raw_id[:-8] if raw_id.endswith(".desktop") else raw_id


def _load_pinned_ids() -> list[str]:
    import json

    raw = None
    try:
        with open(PINNED_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, list):
            raw = data
        elif isinstance(data, dict) and isinstance(data.get("pinned"), list):
            raw = data["pinned"]
    except (OSError, ValueError):
        pass
    if raw is None:
        raw = DEFAULT_PINNED

    result: list[str] = []
    seen: set[str] = set()
    for x in raw:
        if not isinstance(x, str) or not x.strip():
            continue
        did = _desktop_id(x)
        if did not in seen:
            seen.add(did)
            result.append(did)
    return result


def _save_pinned_ids(ids: list[str]) -> None:
    import json

    normalized: list[str] = []
    seen: set[str] = set()
    for x in ids:
        if not isinstance(x, str) or not x.strip():
            continue
        did = _desktop_id(x)
        if did not in seen:
            seen.add(did)
            normalized.append(did)
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(PINNED_FILE, "w", encoding="utf-8") as fh:
            json.dump(normalized, fh, ensure_ascii=False, indent=2)
    except OSError:
        pass


def _resolve_desktop_app(raw_id: str):
    did = _desktop_id(raw_id)
    try:
        info = Gio.DesktopAppInfo.new(did)
    except TypeError:
        info = None
    if info is None:
        return None
    if info.get_is_hidden():
        return None
    return info


def _make_icon_widget(gicon, fallback: str, size: int):
    if gicon is not None:
        img = Gtk.Image.new_from_gicon(gicon, Gtk.IconSize.DND)
    else:
        img = Gtk.Image.new_from_icon_name(fallback, Gtk.IconSize.DND)
    img.set_pixel_size(size)
    return img


def _load_circular_avatar(path: str, size: int):
    if os.path.isfile(path):
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, size, size, True)
            try:
                import cairo

                surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
                ctx = cairo.Context(surface)
                ctx.arc(size / 2.0, size / 2.0, size / 2.0, 0, 2 * 3.141592653589793)
                ctx.clip()
                ox = (size - pb.get_width()) / 2.0
                oy = (size - pb.get_height()) / 2.0
                Gdk.cairo_set_source_pixbuf(ctx, pb, ox, oy)
                ctx.paint()
                return Gtk.Image.new_from_surface(surface)
            except Exception:
                return Gtk.Image.new_from_pixbuf(pb)
        except Exception:
            pass
    img = Gtk.Image.new_from_icon_name("avatar-default-symbolic", Gtk.IconSize.LARGE_TOOLBAR)
    img.set_pixel_size(size)
    return img


def _launch_app(app_info) -> None:
    try:
        display = Gdk.Display.get_default()
        ctx = display.get_app_launch_context() if display else None
        app_info.launch([], ctx)
    except Exception:
        pass


def _run_cmd_fallback(primary: list[str], fallback: list[str] | None = None) -> None:
    import shutil
    import subprocess

    cmd = primary if shutil.which(primary[0]) else fallback
    if not cmd or not shutil.which(cmd[0]):
        return
    try:
        subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        pass


def _create_start_menu_window():
    class StartMenuWindow(Gtk.Window):
        def __init__(self) -> None:
            super().__init__(type=Gtk.WindowType.TOPLEVEL)
            self.set_name("win11-start-root")
            self.set_title("Iniciar")
            self.set_decorated(False)
            self.set_resizable(False)
            self.set_skip_taskbar_hint(True)
            self.set_skip_pager_hint(True)
            self.set_keep_above(True)
            self.set_type_hint(Gdk.WindowTypeHint.DIALOG)
            self.set_default_size(WIN_WIDTH, WIN_HEIGHT)
            self.set_size_request(WIN_WIDTH, WIN_HEIGHT)

            # Visual RGBA para cantos arredondados quando ha composicao
            screen = self.get_screen()
            self._composited = False
            if screen is not None and screen.is_composited():
                visual = screen.get_rgba_visual()
                if visual is not None:
                    self.set_visual(visual)
                    self.set_app_paintable(True)
                    self._composited = True

            self._apply_css()

            self._popup_depth = 0
            self._dialog_open = False
            self._focus_check_id = 0
            self._closing = False
            self._first_draw_done = False

            self._pinned_ids: list[str] = _load_pinned_ids()
            self._pinned_set: set[str] = set(self._pinned_ids)
            self._shown_pinned_count = 0

            # Carregamento tardio (somente apos o primeiro "draw")
            self._apps_loaded = False
            self._all_apps: list[dict] = []
            self._all_apps_built = False
            self._recent_loaded = False
            self._search_extra_loaded = False
            self._settings_search_items: list[dict] = []
            self._recent_search_items: list[dict] = []
            self._current_results: list[dict] = []
            self._last_query = ""

            self._build_ui()
            self._position_window()

            self.connect("key-press-event", self._on_key_press)
            self.connect("focus-out-event", self._on_focus_out)
            self.connect("delete-event", self._on_delete)
            self._draw_handler_id = self.connect("draw", self._on_first_draw)

            self.show_all()
            self._search_entry.grab_focus()

        def _apply_css(self) -> None:
            provider = Gtk.CssProvider()
            provider.load_from_data(CSS)
            screen = Gdk.Screen.get_default()
            if screen is not None:
                Gtk.StyleContext.add_provider_for_screen(
                    screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
                )

        def _position_window(self) -> None:
            display = Gdk.Display.get_default()
            if display is None:
                self.move(383, 74)
                return
            monitor = None
            try:
                seat = display.get_default_seat()
                if seat is not None:
                    pointer = seat.get_pointer()
                    if pointer is not None:
                        _, px, py = pointer.get_position()
                        monitor = display.get_monitor_at_point(px, py)
            except Exception:
                monitor = None
            if monitor is None:
                monitor = display.get_primary_monitor() or display.get_monitor(0)
            if monitor is None:
                self.move(383, 74)
                return

            geo = monitor.get_geometry()
            work = monitor.get_workarea()
            # Abre junto do botao Iniciar: a esquerda ou no centro, conforme a barra
            if _taskbar_centered():
                x = work.x + (work.width - WIN_WIDTH) // 2
            else:
                x = work.x + TASKBAR_GAP
            if work.y + work.height < geo.y + geo.height:
                y = work.y + work.height - WIN_HEIGHT - TASKBAR_GAP
            else:
                y = geo.y + geo.height - TASKBAR_HEIGHT - WIN_HEIGHT - TASKBAR_GAP

            if x < geo.x:
                x = geo.x
            if y < geo.y:
                y = geo.y
            self.move(int(x), int(y))

        def _build_ui(self) -> None:
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            card.set_name("win11-start-card")
            if not self._composited:
                card.get_style_context().add_class("no-compositor")
            self.add(card)

            # Conteudo principal acima do rodape
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            content.set_margin_top(20)
            content.set_margin_start(24)
            content.set_margin_end(24)
            content.set_margin_bottom(10)
            card.pack_start(content, True, True, 0)

            # Campo de pesquisa no topo
            self._search_entry = Gtk.SearchEntry()
            self._search_entry.set_name("start-search")
            self._search_entry.set_placeholder_text(
                "Pesquisar aplicativos, configurações e documentos"
            )
            self._search_entry.connect("search-changed", self._on_search_changed)
            self._search_entry.connect("activate", self._on_search_activate)
            content.pack_start(self._search_entry, False, False, 0)

            # Pilha de paginas (sem animacao pesada)
            self._stack = Gtk.Stack()
            self._stack.set_transition_type(Gtk.StackTransitionType.NONE)
            content.pack_start(self._stack, True, True, 0)

            # Pagina 1: Principal (Fixados + Recomendados)
            self._home_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
            self._stack.add_named(self._home_page, "home")

            # Cabecalho Fixados
            pin_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            pin_title = Gtk.Label(label="Fixados")
            pin_title.set_xalign(0.0)
            pin_title.get_style_context().add_class("section-title")
            pin_header.pack_start(pin_title, True, True, 0)

            all_btn = Gtk.Button(label="Todos os aplicativos  >")
            all_btn.get_style_context().add_class("nav-btn")
            all_btn.set_can_focus(False)
            all_btn.connect("clicked", lambda *_: self._show_all_apps())
            pin_header.pack_end(all_btn, False, False, 0)
            self._home_page.pack_start(pin_header, False, False, 0)

            # Grade 6x3 de Fixados
            self._pin_grid = Gtk.Grid()
            self._pin_grid.set_column_homogeneous(True)
            self._pin_grid.set_row_homogeneous(True)
            self._pin_grid.set_column_spacing(4)
            self._pin_grid.set_row_spacing(6)
            self._pin_grid.set_size_request(-1, 250)
            self._home_page.pack_start(self._pin_grid, False, False, 0)
            self._populate_pinned_grid()

            # Cabecalho Recomendados
            rec_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            rec_header.set_margin_top(4)
            rec_title = self._rec_title = Gtk.Label(label="Recomendados")
            rec_title.set_xalign(0.0)
            rec_title.get_style_context().add_class("section-title")
            rec_header.pack_start(rec_title, True, True, 0)
            self._home_page.pack_start(rec_header, False, False, 0)

            # Grade 2 colunas de Recomendados
            self._recent_grid = Gtk.Grid()
            self._recent_grid.set_column_homogeneous(True)
            self._recent_grid.set_column_spacing(12)
            self._recent_grid.set_row_spacing(6)
            self._home_page.pack_start(self._recent_grid, False, False, 0)

            # Pagina 2: Todos os aplicativos
            self._all_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            self._stack.add_named(self._all_page, "all")

            all_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            all_title = Gtk.Label(label="Todos os aplicativos")
            all_title.set_xalign(0.0)
            all_title.get_style_context().add_class("section-title")
            all_header.pack_start(all_title, True, True, 0)

            back_btn = Gtk.Button(label="<  Voltar")
            back_btn.get_style_context().add_class("nav-btn")
            back_btn.set_can_focus(False)
            back_btn.connect("clicked", lambda *_: self._stack.set_visible_child_name("home"))
            all_header.pack_end(back_btn, False, False, 0)
            self._all_page.pack_start(all_header, False, False, 0)

            all_scroll = Gtk.ScrolledWindow()
            all_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            self._all_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            all_scroll.add(self._all_box)
            self._all_page.pack_start(all_scroll, True, True, 0)

            # Pagina 3: Resultados da pesquisa
            self._search_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            self._stack.add_named(self._search_page, "search")

            res_title = Gtk.Label(label="Melhores resultados")
            res_title.set_xalign(0.0)
            res_title.get_style_context().add_class("section-title")
            self._search_page.pack_start(res_title, False, False, 0)

            search_scroll = Gtk.ScrolledWindow()
            search_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            self._search_list = Gtk.ListBox()
            self._search_list.set_name("search-list")
            self._search_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
            self._search_list.connect("row-activated", self._on_search_row_activated)
            search_scroll.add(self._search_list)
            self._search_page.pack_start(search_scroll, True, True, 0)

            # Rodape: avatar + nome do usuario | botao de energia
            footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            footer.set_name("start-footer")

            user_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            avatar = _load_circular_avatar(os.path.expanduser("~/.face"), 30)
            user_box.pack_start(avatar, False, False, 0)

            real_name = GLib.get_real_name()
            if not real_name or real_name.lower() == "unknown":
                real_name = GLib.get_user_name()
            user_lbl = Gtk.Label(label=real_name)
            user_lbl.get_style_context().add_class("user-name")
            user_box.pack_start(user_lbl, False, False, 0)
            footer.pack_start(user_box, False, False, 0)

            power_btn = Gtk.Button()
            power_btn.get_style_context().add_class("power-btn")
            power_btn.set_tooltip_text("Energia")
            power_btn.set_can_focus(False)
            power_img = Gtk.Image.new_from_icon_name(
                "system-shutdown-symbolic", Gtk.IconSize.MENU
            )
            power_img.set_pixel_size(18)
            power_btn.add(power_img)
            power_btn.connect("clicked", self._on_power_clicked)
            footer.pack_end(power_btn, False, False, 0)

            card.pack_end(footer, False, False, 0)

            self._stack.set_visible_child_name("home")

        # ---------- Fixados ----------
        def _populate_pinned_grid(self) -> None:
            for child in self._pin_grid.get_children():
                self._pin_grid.remove(child)

            shown = 0
            for raw_id in self._pinned_ids:
                if shown >= MAX_PINNED:
                    break
                info = _resolve_desktop_app(raw_id)
                if info is None:
                    continue
                sid = _desktop_id(info.get_id() or raw_id)
                btn = self._create_pin_button(sid, info)
                col = shown % PIN_COLS
                row = shown // PIN_COLS
                self._pin_grid.attach(btn, col, row, 1, 1)
                shown += 1

            self._shown_pinned_count = shown
            if shown == 0:
                hint = Gtk.Label(label="Nenhum aplicativo fixado.")
                hint.get_style_context().add_class("empty-hint")
                self._pin_grid.attach(hint, 0, 0, PIN_COLS, 1)

            self._pin_grid.show_all()

        def _create_pin_button(self, sid: str, info):
            btn = Gtk.Button()
            btn.get_style_context().add_class("pin-btn")
            btn.set_relief(Gtk.ReliefStyle.NONE)
            btn.set_can_focus(False)
            name = info.get_display_name() or info.get_name() or sid
            btn.set_tooltip_text(name)

            vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
            vbox.set_halign(Gtk.Align.CENTER)
            vbox.set_valign(Gtk.Align.START)

            img = _make_icon_widget(info.get_icon(), "application-x-executable", 32)
            vbox.pack_start(img, False, False, 0)

            lbl = Gtk.Label(label=name)
            lbl.get_style_context().add_class("pin-label")
            lbl.set_line_wrap(True)
            lbl.set_line_wrap_mode(Pango.WrapMode.WORD)
            lbl.set_lines(2)
            lbl.set_max_width_chars(13)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            lbl.set_justify(Gtk.Justification.CENTER)
            lbl.set_xalign(0.5)
            lbl.set_yalign(0.0)
            if hasattr(Pango, "attr_insert_hyphens_new"):
                attrs = Pango.AttrList()
                attrs.insert(Pango.attr_insert_hyphens_new(False))
                lbl.set_attributes(attrs)
            vbox.pack_start(lbl, False, False, 0)

            btn.add(vbox)
            btn.connect("clicked", lambda *_: self._open_and_close(info))
            btn.connect("button-press-event", self._on_app_button_press, sid, info)
            return btn

        def _show_pinned_full_notice(self) -> None:
            self._dialog_open = True
            dlg = Gtk.MessageDialog(
                transient_for=self,
                flags=Gtk.DialogFlags.MODAL,
                message_type=Gtk.MessageType.INFO,
                buttons=Gtk.ButtonsType.OK,
                text="Limite de fixados atingido",
            )
            dlg.format_secondary_text(
                f"Já existem {MAX_PINNED} aplicativos fixados. "
                "Desafixe um aplicativo antes de fixar outro."
            )

            def _on_response(dialog, _response_id):
                dialog.destroy()
                self._dialog_open = False
                if not self._closing:
                    self.present()
                    self._search_entry.grab_focus()

            dlg.connect("response", _on_response)
            dlg.show_all()

        def _toggle_pin(self, sid: str) -> None:
            did = _desktop_id(sid)
            if did in self._pinned_set:
                self._pinned_ids = [x for x in self._pinned_ids if x != did]
                self._pinned_set.discard(did)
            else:
                self._pinned_ids = [x for x in self._pinned_ids if _resolve_desktop_app(x) is not None]
                self._pinned_set = set(self._pinned_ids)
                if len(self._pinned_ids) >= MAX_PINNED:
                    self._show_pinned_full_notice()
                    return
                self._pinned_ids.append(did)
                self._pinned_set.add(did)
            _save_pinned_ids(self._pinned_ids)
            self._populate_pinned_grid()

        # ---------- Recomendados ----------
        def _populate_recent_idle(self) -> bool:
            if self._recent_loaded or self._closing:
                return False
            self._recent_loaded = True
            try:
                import json
                with open(os.path.join(CONFIG_DIR, "settings.json"), encoding="utf-8") as fh:
                    if json.load(fh).get("show_recommended", True) is False:
                        self._rec_title.hide()
                        return False
            except (OSError, ValueError, AttributeError):
                pass

            try:
                mgr = Gtk.RecentManager.get_default()
                items = mgr.get_items()
            except Exception:
                items = []

            items.sort(key=lambda it: it.get_modified(), reverse=True)
            found = []
            for it in items:
                if len(found) >= MAX_RECENT:
                    break
                uri = it.get_uri()
                if not uri:
                    continue
                path = None
                if uri.startswith("file://"):
                    try:
                        path, _ = GLib.filename_from_uri(uri)
                    except GLib.Error:
                        continue
                    if not path or not os.path.exists(path):
                        continue
                else:
                    continue
                found.append((it, uri, path))

            if not found:
                hint = Gtk.Label(label="Nenhum arquivo recente.")
                hint.set_xalign(0.0)
                hint.get_style_context().add_class("empty-hint")
                self._recent_grid.attach(hint, 0, 0, 2, 1)
                self._recent_grid.show_all()
                return False

            for idx, (it, uri, path) in enumerate(found):
                name = it.get_display_name() or os.path.basename(path)
                parent = os.path.basename(os.path.dirname(path)) or path
                btn = Gtk.Button()
                btn.get_style_context().add_class("recent-btn")
                btn.set_relief(Gtk.ReliefStyle.NONE)
                btn.set_can_focus(False)
                btn.set_tooltip_text(path)

                row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                img = _make_icon_widget(it.get_gicon(), "text-x-generic", 28)
                row_box.pack_start(img, False, False, 0)

                txt_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                txt_box.set_valign(Gtk.Align.CENTER)
                n_lbl = Gtk.Label(label=name)
                n_lbl.set_xalign(0.0)
                n_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                n_lbl.get_style_context().add_class("recent-name")
                txt_box.pack_start(n_lbl, False, False, 0)

                s_lbl = Gtk.Label(label=parent)
                s_lbl.set_xalign(0.0)
                s_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                s_lbl.get_style_context().add_class("recent-sub")
                txt_box.pack_start(s_lbl, False, False, 0)

                row_box.pack_start(txt_box, True, True, 0)
                btn.add(row_box)
                btn.connect("clicked", lambda _b, u=uri: self._open_uri_and_close(u))
                self._recent_grid.attach(btn, idx % 2, idx // 2, 1, 1)

            self._recent_grid.show_all()
            return False

        # ---------- Indice de apps & Todos os aplicativos ----------
        def _ensure_apps_loaded(self) -> None:
            if self._apps_loaded:
                return
            self._apps_loaded = True
            entries = []
            seen = set()
            for info in Gio.AppInfo.get_all():
                if not isinstance(info, Gio.DesktopAppInfo):
                    continue
                if not info.should_show():
                    continue
                raw_id = info.get_id() or ""
                sid = _desktop_id(raw_id) if raw_id.strip() else ""
                if not sid or sid in seen:
                    continue
                seen.add(sid)
                name = info.get_display_name() or info.get_name() or sid
                desc = info.get_description() or ""
                try:
                    kws = " ".join(info.get_keywords() or [])
                except Exception:
                    kws = ""
                entries.append(
                    {
                        "id": sid,
                        "info": info,
                        "name": name,
                        "desc": desc,
                        "norm_name": _normalize(name),
                        "norm_kw": _normalize(kws),
                        "norm_desc": _normalize(desc),
                    }
                )
            entries.sort(key=lambda e: e["norm_name"])
            self._all_apps = entries

        def _load_all_apps_idle(self) -> bool:
            if self._closing:
                return False
            self._ensure_apps_loaded()
            return False

        def _build_all_apps_view(self) -> None:
            if self._all_apps_built:
                return
            self._ensure_apps_loaded()
            self._all_apps_built = True

            last_letter = None
            for entry in self._all_apps:
                first = entry["norm_name"][:1].upper() if entry["norm_name"] else "#"
                if not first.isalpha():
                    first = "#"
                if first != last_letter:
                    last_letter = first
                    hdr = Gtk.Label(label=first)
                    hdr.set_xalign(0.0)
                    hdr.get_style_context().add_class("alpha-header")
                    self._all_box.pack_start(hdr, False, False, 0)

                btn = Gtk.Button()
                btn.get_style_context().add_class("list-row")
                btn.set_relief(Gtk.ReliefStyle.NONE)
                btn.set_can_focus(False)

                hb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
                img = _make_icon_widget(
                    entry["info"].get_icon(), "application-x-executable", 24
                )
                hb.pack_start(img, False, False, 0)

                lbl = Gtk.Label(label=entry["name"])
                lbl.set_xalign(0.0)
                lbl.set_ellipsize(Pango.EllipsizeMode.END)
                lbl.get_style_context().add_class("result-name")
                hb.pack_start(lbl, True, True, 0)

                btn.add(hb)
                info = entry["info"]
                sid = entry["id"]
                btn.connect("clicked", lambda _b, i=info: self._open_and_close(i))
                btn.connect("button-press-event", self._on_app_button_press, sid, info)
                self._all_box.pack_start(btn, False, False, 0)

            self._all_box.show_all()

        def _show_all_apps(self) -> None:
            self._build_all_apps_view()
            self._stack.set_visible_child_name("all")

        # ---------- Pesquisa ----------
        def _run_search(self, query: str) -> None:
            self._last_query = query
            if not query:
                self._current_results = []
                self._stack.set_visible_child_name("home")
                return

            self._ensure_apps_loaded()
            if not self._search_extra_loaded:
                self._search_extra_loaded = True
                self._settings_search_items = [
                    {
                        "target": f"{mod}:{key}",
                        "title": title,
                        "norm_title": _normalize(title),
                        "norm_kw": _normalize(kws),
                    }
                    for mod, key, title, kws in SETTINGS_INDEX
                ]
                rec_items = []
                try:
                    mgr = Gtk.RecentManager.get_default()
                    items = mgr.get_items()
                    items.sort(key=lambda it: it.get_modified(), reverse=True)
                    seen_uris = set()
                    for it in items:
                        uri = it.get_uri()
                        if not uri or not uri.startswith("file://") or uri in seen_uris:
                            continue
                        seen_uris.add(uri)
                        try:
                            path, _ = GLib.filename_from_uri(uri)
                        except GLib.Error:
                            continue
                        name = it.get_display_name() or os.path.basename(path)
                        if not name:
                            continue
                        rec_items.append(
                            {
                                "uri": uri,
                                "path": path,
                                "name": name,
                                "parent": os.path.basename(os.path.dirname(path)) or path,
                                "gicon": it.get_gicon(),
                                "norm_name": _normalize(name),
                            }
                        )
                except Exception:
                    pass
                self._recent_search_items = rec_items

            norm_q = _normalize(query)

            scored = []
            for e in self._all_apps:
                if e["norm_name"].startswith(norm_q):
                    score = 0
                elif norm_q in e["norm_name"]:
                    score = 1
                elif norm_q in e["norm_kw"]:
                    score = 2
                elif norm_q in e["norm_desc"]:
                    score = 3
                else:
                    continue
                scored.append((score, 0, e["norm_name"], "app", e))

            for s in self._settings_search_items:
                if s["norm_title"].startswith(norm_q):
                    score = 0
                elif norm_q in s["norm_title"]:
                    score = 1
                elif norm_q in s["norm_kw"]:
                    score = 2
                else:
                    continue
                scored.append((score, 1, s["norm_title"], "setting", s))

            for d in self._recent_search_items:
                if d["norm_name"].startswith(norm_q):
                    score = 0
                elif norm_q in d["norm_name"]:
                    score = 1
                else:
                    continue
                if not os.path.exists(d["path"]):
                    continue
                scored.append((score, 2, d["norm_name"], "doc", d))

            scored.sort(key=lambda item: (item[0], item[1], item[2]))

            for child in self._search_list.get_children():
                self._search_list.remove(child)

            self._current_results = []
            if scored:
                for _score, _kord, _key, kind, e in scored[:30]:
                    row = Gtk.ListBoxRow()
                    hb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
                    hb.set_margin_top(6)
                    hb.set_margin_bottom(6)
                    hb.set_margin_start(8)
                    hb.set_margin_end(8)

                    if kind == "app":
                        img = _make_icon_widget(
                            e["info"].get_icon(), "application-x-executable", 28
                        )
                        hb.pack_start(img, False, False, 0)

                        vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                        n_lbl = Gtk.Label(label=e["name"])
                        n_lbl.set_xalign(0.0)
                        n_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                        n_lbl.get_style_context().add_class("result-name")
                        vb.pack_start(n_lbl, False, False, 0)
                        if e["desc"]:
                            d_lbl = Gtk.Label(label=e["desc"])
                            d_lbl.set_xalign(0.0)
                            d_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                            d_lbl.get_style_context().add_class("result-desc")
                            vb.pack_start(d_lbl, False, False, 0)

                        hb.pack_start(vb, True, True, 0)

                        ebox = Gtk.EventBox()
                        ebox.set_visible_window(False)
                        ebox.add(hb)
                        ebox.connect(
                            "button-press-event", self._on_app_button_press, e["id"], e["info"]
                        )
                        row.add(ebox)
                        self._search_list.add(row)
                        self._current_results.append({"kind": "app", "info": e["info"]})
                    elif kind == "setting":
                        img = _make_icon_widget(None, "preferences-system", 28)
                        hb.pack_start(img, False, False, 0)

                        vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                        n_lbl = Gtk.Label(label=e["title"])
                        n_lbl.set_xalign(0.0)
                        n_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                        n_lbl.get_style_context().add_class("result-name")
                        vb.pack_start(n_lbl, False, False, 0)
                        d_lbl = Gtk.Label(label="Configurações")
                        d_lbl.set_xalign(0.0)
                        d_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                        d_lbl.get_style_context().add_class("result-desc")
                        vb.pack_start(d_lbl, False, False, 0)
                        hb.pack_start(vb, True, True, 0)

                        row.add(hb)
                        self._search_list.add(row)
                        self._current_results.append(
                            {"kind": "setting", "target": e["target"]}
                        )
                    else:
                        img = _make_icon_widget(e["gicon"], "text-x-generic", 28)
                        hb.pack_start(img, False, False, 0)

                        vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                        n_lbl = Gtk.Label(label=e["name"])
                        n_lbl.set_xalign(0.0)
                        n_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                        n_lbl.get_style_context().add_class("result-name")
                        vb.pack_start(n_lbl, False, False, 0)
                        d_lbl = Gtk.Label(label=f"Documento recente · {e['parent']}")
                        d_lbl.set_xalign(0.0)
                        d_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                        d_lbl.get_style_context().add_class("result-desc")
                        vb.pack_start(d_lbl, False, False, 0)
                        hb.pack_start(vb, True, True, 0)

                        row.add(hb)
                        self._search_list.add(row)
                        self._current_results.append({"kind": "doc", "uri": e["uri"]})
            else:
                row = Gtk.ListBoxRow()
                hb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
                hb.set_margin_top(10)
                hb.set_margin_bottom(10)
                hb.set_margin_start(10)
                hb.set_margin_end(10)

                img = Gtk.Image.new_from_icon_name(
                    "system-search-symbolic", Gtk.IconSize.LARGE_TOOLBAR
                )
                img.set_pixel_size(24)
                hb.pack_start(img, False, False, 0)

                vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                n_lbl = Gtk.Label(label=f'Pesquisar na Web: "{query}"')
                n_lbl.set_xalign(0.0)
                n_lbl.get_style_context().add_class("result-name")
                vb.pack_start(n_lbl, False, False, 0)
                d_lbl = Gtk.Label(label="Abrir no navegador padrão")
                d_lbl.set_xalign(0.0)
                d_lbl.get_style_context().add_class("result-desc")
                vb.pack_start(d_lbl, False, False, 0)
                hb.pack_start(vb, True, True, 0)

                row.add(hb)
                self._search_list.add(row)
                self._current_results.append({"kind": "web", "query": query})

            self._search_list.show_all()
            first_row = self._search_list.get_row_at_index(0)
            if first_row is not None:
                self._search_list.select_row(first_row)
            self._stack.set_visible_child_name("search")

        def _on_search_changed(self, entry) -> None:
            self._run_search(entry.get_text().strip())

        def _activate_result_index(self, idx: int) -> None:
            if 0 <= idx < len(self._current_results):
                item = self._current_results[idx]
                if item["kind"] == "app":
                    self._open_and_close(item["info"])
                elif item["kind"] == "setting":
                    self._close_app()
                    _run_cmd_fallback(["win11-settings", item["target"]])
                elif item["kind"] == "doc":
                    self._open_uri_and_close(item["uri"])
                elif item["kind"] == "web":
                    import urllib.parse

                    url = "https://www.google.com/search?q=" + urllib.parse.quote_plus(
                        item["query"]
                    )
                    self._open_uri_and_close(url)

        def _on_search_activate(self, entry) -> None:
            query = entry.get_text().strip()
            if not query:
                return
            if query != self._last_query or not self._current_results:
                self._run_search(query)
            row = self._search_list.get_selected_row()
            idx = row.get_index() if row is not None else 0
            self._activate_result_index(idx)

        def _on_search_row_activated(self, _listbox, row) -> None:
            self._activate_result_index(row.get_index())

        def _move_search_selection(self, delta: int) -> None:
            if not self._current_results:
                return
            cur = self._search_list.get_selected_row()
            idx = cur.get_index() if cur is not None else -1
            new_idx = max(0, min(len(self._current_results) - 1, idx + delta))
            row = self._search_list.get_row_at_index(new_idx)
            if row is not None:
                self._search_list.select_row(row)
                row.grab_focus()
                self._search_entry.grab_focus_without_selecting()
                self._search_entry.set_position(-1)

        # ---------- Menus (contexto e energia) ----------
        def _track_popup_menu(self, menu) -> None:
            self._popup_depth += 1

            def _on_deactivate(_m):
                def _release():
                    self._popup_depth = max(0, self._popup_depth - 1)
                    if self._popup_depth == 0 and not self._dialog_open and not self._closing:
                        if not self.is_active():
                            self._close_app(reason="focus-out")
                        else:
                            self._search_entry.grab_focus()
                    return False

                GLib.timeout_add(120, _release)

            menu.connect("deactivate", _on_deactivate)

        def _on_app_button_press(self, _widget, event, sid: str, info) -> bool:
            if event.button != 3:
                return False
            menu = Gtk.Menu()
            open_item = Gtk.MenuItem(label="Abrir")
            open_item.connect("activate", lambda *_: self._open_and_close(info))
            menu.append(open_item)

            if sid in self._pinned_set:
                pin_item = Gtk.MenuItem(label="Desafixar do Iniciar")
            else:
                pin_item = Gtk.MenuItem(label="Fixar no Iniciar")
            pin_item.connect("activate", lambda *_: self._toggle_pin(sid))
            menu.append(pin_item)

            menu.show_all()
            self._track_popup_menu(menu)
            menu.popup_at_pointer(event)
            return True

        def _on_power_clicked(self, button) -> None:
            menu = Gtk.Menu()

            lock_item = Gtk.MenuItem(label="Bloquear")
            lock_item.connect("activate", lambda *_: self._power_action("lock"))
            menu.append(lock_item)

            suspend_item = Gtk.MenuItem(label="Suspender")
            suspend_item.connect("activate", lambda *_: self._power_action("suspend"))
            menu.append(suspend_item)

            menu.append(Gtk.SeparatorMenuItem())

            reboot_item = Gtk.MenuItem(label="Reiniciar")
            reboot_item.connect("activate", lambda *_: self._confirm_power("reboot"))
            menu.append(reboot_item)

            off_item = Gtk.MenuItem(label="Desligar")
            off_item.connect("activate", lambda *_: self._confirm_power("poweroff"))
            menu.append(off_item)

            menu.show_all()
            self._track_popup_menu(menu)
            menu.popup_at_widget(
                button, Gdk.Gravity.NORTH_EAST, Gdk.Gravity.SOUTH_EAST, None
            )

        def _confirm_power(self, action: str) -> None:
            if action == "reboot":
                title = "Reiniciar o computador?"
                detail = "Os programas abertos serão encerrados."
                confirm_label = "Reiniciar"
            else:
                title = "Desligar o computador?"
                detail = "Os programas abertos serão encerrados."
                confirm_label = "Desligar"

            self._dialog_open = True
            dlg = Gtk.MessageDialog(
                transient_for=self,
                flags=Gtk.DialogFlags.MODAL,
                message_type=Gtk.MessageType.QUESTION,
                buttons=Gtk.ButtonsType.NONE,
                text=title,
            )
            dlg.format_secondary_text(detail)
            dlg.add_button("Cancelar", Gtk.ResponseType.CANCEL)
            dlg.add_button(confirm_label, Gtk.ResponseType.OK)
            dlg.set_default_response(Gtk.ResponseType.CANCEL)

            def _on_response(dialog, response_id):
                dialog.destroy()
                self._dialog_open = False
                if response_id == Gtk.ResponseType.OK:
                    self._power_action(action)
                elif not self._closing:
                    self.present()
                    self._search_entry.grab_focus()

            dlg.connect("response", _on_response)
            dlg.show_all()

        def _power_action(self, action: str) -> None:
            self._close_app()
            if action == "lock":
                _run_cmd_fallback(["xflock4"])
            elif action == "suspend":
                _run_cmd_fallback(
                    ["systemctl", "suspend"], ["xfce4-session-logout", "--suspend"]
                )
            elif action == "reboot":
                _run_cmd_fallback(
                    ["xfce4-session-logout", "--reboot"], ["systemctl", "reboot"]
                )
            elif action == "poweroff":
                _run_cmd_fallback(
                    ["xfce4-session-logout", "--halt"], ["systemctl", "poweroff"]
                )

        # ---------- Eventos de janela e teclado ----------
        def _on_key_press(self, _widget, event) -> bool:
            keyval = event.keyval
            if keyval == Gdk.KEY_Escape:
                self._close_app()
                return True

            if self._stack.get_visible_child_name() == "search":
                if keyval == Gdk.KEY_Down:
                    self._move_search_selection(1)
                    return True
                if keyval == Gdk.KEY_Up:
                    self._move_search_selection(-1)
                    return True
                if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
                    self._on_search_activate(self._search_entry)
                    return True

            # Digitar em qualquer lugar foca o campo de pesquisa
            state = event.state & (
                Gdk.ModifierType.CONTROL_MASK
                | Gdk.ModifierType.MOD1_MASK
                | Gdk.ModifierType.SUPER_MASK
            )
            if not state and not self._search_entry.has_focus():
                ch = Gdk.keyval_to_unicode(keyval)
                if ch and chr(ch).isprintable():
                    self._search_entry.grab_focus()
                    cur = self._search_entry.get_text()
                    self._search_entry.set_text(cur + chr(ch))
                    self._search_entry.set_position(-1)
                    return True
            return False

        def _on_focus_out(self, _widget, _event) -> bool:
            if BENCH_MODE or self._popup_depth > 0 or self._dialog_open or self._closing:
                return False
            if self._focus_check_id:
                GLib.source_remove(self._focus_check_id)
            self._focus_check_id = GLib.timeout_add(90, self._deferred_focus_check)
            return False

        def _deferred_focus_check(self) -> bool:
            self._focus_check_id = 0
            if self._closing or self._popup_depth > 0 or self._dialog_open:
                return False
            if not self.is_active():
                self._close_app(reason="focus-out")
            return False

        def _on_delete(self, *_args) -> bool:
            self._close_app()
            return True

        def _open_and_close(self, info) -> None:
            _launch_app(info)
            self._close_app()

        def _open_uri_and_close(self, uri: str) -> None:
            try:
                Gio.AppInfo.launch_default_for_uri(uri, None)
            except Exception:
                pass
            self._close_app()

        def _close_app(self, reason: str = "") -> None:
            if self._closing:
                return
            self._closing = True
            if reason == "focus-out":
                _record_focus_close()
            if self._focus_check_id:
                GLib.source_remove(self._focus_check_id)
                self._focus_check_id = 0
            _release_lock()
            Gtk.main_quit()

        def _on_first_draw(self, *_args) -> bool:
            if self._first_draw_done:
                return False
            self._first_draw_done = True
            if self._draw_handler_id:
                self.disconnect(self._draw_handler_id)
                self._draw_handler_id = 0
            if BENCH_MODE:
                elapsed_ms = _process_elapsed_ms()
                print(f"{elapsed_ms:.1f}", flush=True)
                GLib.idle_add(self._close_app)
                return False
            # Tarefas pesadas somente apos a primeira pintura
            GLib.idle_add(self._populate_recent_idle)
            GLib.idle_add(self._load_all_apps_idle)
            return False

    return StartMenuWindow()


def main() -> int:
    global _in_gtk_main
    if not _acquire_or_toggle_lock():
        return 0
    signal.signal(signal.SIGTERM, _on_sigterm)
    signal.signal(signal.SIGINT, _on_sigterm)

    _import_gui()
    if _terminate_requested:
        _release_lock()
        return 0

    win = _create_start_menu_window()
    if _terminate_requested:
        _release_lock()
        return 0

    win.present()
    _in_gtk_main = True
    if _terminate_requested:
        _release_lock()
        return 0
    try:
        Gtk.main()
    finally:
        _in_gtk_main = False
        _release_lock()
    return 0


if __name__ == "__main__":
    sys.exit(main())
