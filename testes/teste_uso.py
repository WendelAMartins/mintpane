"""Uso real: mouse e teclado via XTest na janela do Explorador, em pasta de exemplo propria."""
import faulthandler;faulthandler.dump_traceback_later(58,exit=True)
import sys,os,ctypes,pathlib,shutil,traceback,tempfile
sys.dont_write_bytecode=True; sys.path.insert(0,'build/explorer-lib'); S=sys.argv[1]
import explorador as X; X.CONFIG_PATH=S+'/cfg-teste/config.json'
from gi.repository import Gtk,Gdk,GLib,Gio
xl=ctypes.CDLL('libX11.so.6'); xt=ctypes.CDLL('libXtst.so.6'); xl.XOpenDisplay.restype=ctypes.c_void_p; d=ctypes.c_void_p(xl.XOpenDisplay(None)); xl.XKeysymToKeycode.argtypes=[ctypes.c_void_p,ctypes.c_ulong]
fl=lambda:xl.XFlush(d)
def mv(x,y): xt.XTestFakeMotionEvent(d,-1,int(x),int(y),0); fl()
def bt(b,p): xt.XTestFakeButtonEvent(d,b,p,0); fl()
def kc(n): return xl.XKeysymToKeycode(d,Gdk.keyval_from_name(n))
def tecla(*ns):
    for n in ns: xt.XTestFakeKeyEvent(d,kc(n),1,0)
    for n in reversed(ns): xt.XTestFakeKeyEvent(d,kc(n),0,0)
    fl()
R=pathlib.Path(tempfile.mkdtemp(prefix='exp-uso-',dir=S)); (R/'Destino').mkdir()
for n in 'abcd': (R/f'{n}.txt').write_text(n)
ok=ruim=0
def ck(n,c,ex=''):
    global ok,ruim; ok+=bool(c); ruim+=not c; print(('ok     ' if c else 'FALHOU ')+n,'' if c else ex)
ck_orig=ck
X.preparar(); erros=[]; sys.excepthook=lambda *a:(erros.append(a[1]),traceback.print_exception(*a))
j=X.abrir_janela([str(R)]); ls=lambda p=R:sorted(os.listdir(p))
def org(): return j.get_window().get_origin()[1:]
def lin(nome,modo='tree'):
    for r in j._store:
        if r[0]==nome: p=r.path
    a=j._tree.get_cell_area(p,j._tree.get_column(0)); x,y=j._tree.convert_bin_window_to_widget_coords(a.x+60,a.y+a.height//2); x,y=j._tree.translate_coordinates(j,x,y); ox,oy=org(); return ox+x,oy+y
def arr(a,b):
    mv(*a); yield 120; bt(1,1); yield 120
    for i in range(1,9): mv(a[0]+(b[0]-a[0])*i/8,a[1]+(b[1]-a[1])*i/8); yield 40
    yield 250; mv(b[0]+1,b[1]); yield 200; bt(1,0); yield 1300
def dlg(): return [w for w in Gtk.Window.list_toplevels() if isinstance(w,Gtk.Dialog) and w.get_visible()]
def cl(p,b=1): mv(*p); bt(b,1); bt(b,0)
def roda():
    yield 1300; ck('janela com foco',j.is_active())
    if not j.is_active(): return
    cl(lin('a.txt')); yield 200; tecla('Control_L','c'); yield 200; tecla('Control_L','v'); yield 1200; ck('Ctrl+C Ctrl+V na mesma pasta','a - Copia.txt' in ls(),ls())
    tecla('Control_L','z'); yield 1300; ck('Ctrl+Z desfaz a copia','a - Copia.txt' not in ls(),ls())
    yield from arr(lin('b.txt'),(lin('d.txt')[0],lin('d.txt')[1]+120)); ck('arrastar p/ mesma pasta nao duplica',len(ls())==5,ls())
    cl(lin('a.txt')); yield 200; xt.XTestFakeKeyEvent(d,kc('Shift_L'),1,0); cl(lin('c.txt')); xt.XTestFakeKeyEvent(d,kc('Shift_L'),0,0); fl(); yield 300; ck('Shift+clique seleciona 3',len(j._obter_selecionados())==3,[i.nome for i in j._obter_selecionados()])
    yield from arr(lin('b.txt'),lin('Destino')); ck('arrastar 3 p/ subpasta move',ls(R/'Destino')==['a.txt','b.txt','c.txt'] and ls()==['Destino','d.txt'],(ls(),ls(R/'Destino')))
    tecla('Control_L','z'); yield 1300; ck('desfaz o mover',len(ls())==5,ls())
    cl(lin('d.txt')); yield 200; tecla('F2'); yield 500; ck('F2 abre renomear',len(dlg())==1); tecla('z'); tecla('Return'); yield 900; ck('renomeou mantendo extensao','z.txt' in ls(),ls())
    tecla('Control_L','Shift_L','n'); yield 600; tecla('p'); tecla('Return'); yield 1000; ck('nova pasta com nome','p' in ls(),ls())
    ck('nova pasta fica selecionada',[i.nome for i in j._obter_selecionados()]==['p'])
    cl(lin('b.txt')); yield 300; cl((lin('b.txt')[0],lin('z.txt')[1]+90)); yield 300; xt.XTestFakeKeyEvent(d,kc('Control_L'),1,0); yield from arr(lin('b.txt'),lin('Destino')); xt.XTestFakeKeyEvent(d,kc('Control_L'),0,0); fl(); yield 200; ck('Ctrl+arrastar copia','b.txt' in ls() and ls(R/'Destino')==['b.txt'],(ls(),ls(R/'Destino')))
    yield from arr(lin('b.txt'),lin('Destino')); ck('conflito pergunta',[w for w in dlg() if 'Substituir' in w.get_title()],[w.get_title() for w in dlg()]); os.system(f'xfce4-screenshooter -w -s {S}/conflito.png'); tecla('Escape'); yield 900; ck('cancelar conflito nao perde','b.txt' in ls()); os.unlink(R/'Destino'/'b.txt'); yield 900
    cl(lin('a.txt')); yield 500; xt.XTestFakeKeyEvent(d,kc('Control_L'),1,0); cl(lin('c.txt')); yield 500; cl(lin('z.txt')); yield 500; n1=len(j._obter_selecionados()); cl(lin('c.txt')); xt.XTestFakeKeyEvent(d,kc('Control_L'),0,0); fl(); yield 300; ck('Ctrl+clique marca e desmarca',(n1,[i.nome for i in j._obter_selecionados()])==(3,['a.txt','z.txt']),(n1,[i.nome for i in j._obter_selecionados()]))
    p=lin('Destino'); cl(p); yield 60; cl(p); yield 900; ck('duplo clique entra na mesma janela',j.get_title()=='Destino',j.get_title())
    tecla('Alt_L','Left'); yield 700; ck('Alt+Esq volta',j.get_title()==R.name)
    cl(lin('a.txt')); yield 200; tecla('Delete'); yield 1300; ck('Del manda p/ Lixeira','a.txt' not in ls()); tecla('Control_L','z'); yield 1500; ck('Ctrl+Z traz de volta','a.txt' in ls(),ls())
    cl(lin('a.txt')); yield 200; tecla('Shift_L','Delete'); yield 600; ck('Shift+Del pergunta',len(dlg())==1); tecla('Escape'); yield 600; ck('Esc nao apaga','a.txt' in ls())
    cl(lin('a.txt')); yield 200; tecla('Control_L','x'); tecla('Control_L','t'); yield 600; j.navegar((R/'Destino').as_uri()); yield 700; tecla('Control_L','v'); yield 1200; ck('recortar e colar em outra aba','a.txt' in ls(R/'Destino') and 'a.txt' not in ls(),(ls(),ls(R/'Destino'))); tecla('Control_L','w'); yield 600; ck('Ctrl+W fecha so a aba',len(j._abas)==1)
    cl(lin('b.txt'),3); yield 500; mn=[w for w in Gtk.Window.list_toplevels() if w.get_visible() and isinstance(w.get_child(),Gtk.Menu)]; ck('menu do botao direito',mn,mn); os.system(f'xfce4-screenshooter -f -s {S}/menu.png'); tecla('Escape'); yield 400
    j._selecionar_tudo(); j._abrir_propriedades_pasta_atual(); yield 900; os.system(f'xfce4-screenshooter -w -s {S}/prop.png'); [w.destroy() for w in Gtk.Window.list_toplevels() if isinstance(w,X.JanelaPropriedades)]; yield 200
    fundo=R/'/'.join(['Uma pasta com nome bem comprido']*8); fundo.mkdir(parents=True); w0=j.get_size()[0]; j.navegar(fundo.as_uri()); yield 900; ck('caminho longo nao alarga',j.get_size()[0]==w0,(w0,j.get_size())); os.system(f'xfce4-screenshooter -w -s {S}/longo.png')
g=roda()
def anda():
    try: GLib.timeout_add(next(g),anda)
    except StopIteration: Gtk.main_quit()
    except Exception as e: erros.append(e); traceback.print_exc(); Gtk.main_quit()
    return False
GLib.idle_add(anda); GLib.timeout_add_seconds(57,Gtk.main_quit)
try: Gtk.main()
finally: bt(1,0); shutil.rmtree(R); shutil.rmtree(S+'/cfg-teste',ignore_errors=True)
print('passou',ok,'falhou',ruim,'excecoes',len(erros))
