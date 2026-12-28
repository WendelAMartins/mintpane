import os,sys,tempfile,shutil,pathlib
sys.dont_write_bytecode=True;sys.path.insert(0,'build/explorer-lib');import arquivos as A
from gi.repository import Gio,GLib
T=pathlib.Path(tempfile.mkdtemp(prefix='exp-teste-',dir=sys.argv[1]));G=lambda p:Gio.File.new_for_path(str(p))
ruim=0
def rod(t,o,d,resp):
    L=GLib.MainLoop();r={};x=A.Tarefa(t,[G(o)],G(d));GLib.timeout_add_seconds(8,lambda:(r.setdefault('fim','TRAVOU'),L.quit()) and False)
    x.iniciar(None,lambda a,b,c:c(resp,True),lambda f,e,c:(r.update(fim=(len(f),e,c)),L.quit()));L.run();return r['fim']
try:
    n=0
    for t in('mover','copiar'):
        for resp in('substituir','ignorar','manter_ambos'):
            for quem in('pasta','arq'):
                n+=1;b=T/str(n);(b/'o'/'pasta').mkdir(parents=True);(b/'o'/'pasta'/'f').write_text('vale');(b/'o'/'arq').write_text('vale');os.symlink(b/'o',b/'lk')
                r=rod(t,b/'o'/quem,b/'lk',resp);alvo=b/'o'/('pasta/f' if quem=='pasta' else 'arq')
                ok=alvo.exists() and alvo.read_text()=='vale';ruim+=not ok;print('ok ' if ok else 'PERDEU',t,resp,quem,r,sorted(os.listdir(b/'o')))
    b=T/'ff';b.mkdir();(b/'d').mkdir();(b/'o').mkdir();os.mkfifo(b/'o'/'fifo');(b/'o'/'x').write_text('1');r=rod('copiar',b/'o',b/'d','ignorar');print('fifo',r,os.path.exists(b/'d'/'o'/'x'));ruim+=r=='TRAVOU'
finally: shutil.rmtree(T)
print('ruins',ruim)
