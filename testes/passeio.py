"""Percorre todas as telas de Configuracoes sem alterar o sistema.
Uso: passeio.py <pasta-lib> <pasta-saida>"""
import sys, os, subprocess, traceback, importlib, threading, time
lib, out = sys.argv[1:3]; sys.argv = ['win11-settings']; sys.path.insert(0, lib); os.makedirs(out, exist_ok=True)
import gi; gi.require_version('Gtk','3.0'); from gi.repository import Gtk, GLib
import cairo
log = []; atual = ['inicio']; O = subprocess.Popen.__init__
MUTA = {'pkexec','sudo','passwd','useradd'}
def novo(self, args, *a, **k):
    l = [str(x) for x in (args if isinstance(args,(list,tuple)) else [args])]; s = ' '.join(l)
    b = os.path.basename(l[0])
    if b == 'env': b = next((os.path.basename(x) for x in l[1:] if '=' not in x), b)
    ruim = b in MUTA or (b == 'xfconf-query' and {'-s','-r','--set','--reset'} & set(l)) \
      or (b == 'gsettings' and 'set' in l) or (b == 'xinput' and 'set-prop' in s) or (b == 'xrandr' and '--output' in l) \
      or (b == 'pactl' and 'set-' in s) or (b == 'bluetoothctl' and any(w in s for w in ('power','scan','pair','connect','remove'))) \
      or (b == 'nmcli' and any(w in l for w in ('up','down','modify','delete','connect','on','off','hotspot')))
    log.append((atual[0], 'BLOQUEADO' if ruim else 'ok', s[:150]))
    if ruim: args = ['false']; k['shell'] = False
    return O(self, args, *a, **k)
subprocess.Popen.__init__ = novo
erros = []
sys.excepthook = lambda *e: erros.append((atual[0], ''.join(traceback.format_exception(*e))[-700:]))
threading.excepthook = lambda e: erros.append((atual[0], 'thread: ' + ''.join(traceback.format_exception(e.exc_type, e.exc_value, e.exc_traceback))[-700:]))
import app_settings as A
cls = next(v for v in vars(A).values() if isinstance(v, type) and issubclass(v, Gtk.Window) and v.__module__ == 'app_settings')
app = cls(); app.show_all()
def esperar(s):
    f = time.time() + s
    while time.time() < f:
        while Gtk.events_pending(): Gtk.main_iteration_do(False)
        time.sleep(.02)
def foto(n):
    w, h = app.get_size(); c = cairo.ImageSurface(cairo.FORMAT_RGB24, w, h); app.draw(cairo.Context(c)); c.write_to_png(f'{out}/{n}.png')
alvos = [('nav', i[0]) for i in app.nav_items]
for m in ('pg_sistema','pg_dispositivos','pg_rede','pg_pessoal','pg_conta_hora'):
    try: alvos += [(m, c) for c in importlib.import_module(m).PAGES]
    except Exception: erros.append((m, traceback.format_exc()[-700:]))
tempos = []
for m, c in alvos:
    atual[0] = f'{m}:{c}'; t = time.time()
    try:
        app.select_page_by_name(c) if m == 'nav' else app.open_subpage(m, c)
        while Gtk.events_pending(): Gtk.main_iteration_do(False)
        tempos.append((int((time.time()-t)*1000), atual[0])); esperar(1.0); foto(f'{m}-{c}'.replace(' ', '_').replace('/', '_'))
    except Exception: erros.append((atual[0], traceback.format_exc()[-700:]))
print('telas', len(alvos), 'erros', len(erros)); [print('ERRO', *e) for e in erros]
print('BLOQUEADOS'); [print(' ', *l) for l in sorted({x for x in log if x[1] != 'ok'})]
print('mais lentas ms', sorted(tempos, reverse=True)[:8])
sys.stdout.flush(); os._exit(0)
