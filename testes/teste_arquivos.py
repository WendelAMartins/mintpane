"""Testes das operacoes de arquivo do Explorador. So mexe em pastas temporarias proprias."""
import os,sys,tempfile,shutil,hashlib,pathlib,time
sys.dont_write_bytecode=True
sys.path.insert(0,sys.argv[1]); import arquivos as A
from gi.repository import Gio,GLib
T=pathlib.Path(tempfile.mkdtemp(prefix='exp-teste-',dir=sys.argv[2])); X=pathlib.Path(tempfile.mkdtemp(prefix='exp-teste-',dir='/dev/shm'))
G=lambda p:Gio.File.new_for_path(str(p)); ok=ruim=0
def arv(p): return {str(q.relative_to(p)):('L:'+os.readlink(q)) if q.is_symlink() else ('D' if q.is_dir() else hashlib.md5(q.read_bytes()).hexdigest()) for q in sorted(p.rglob('*'))}
def ck(n,c,ex=''):
    global ok,ruim
    if c: ok+=1
    else: ruim+=1; print('FALHOU',n,ex)
def rod(tipo,orig,dest=None,resp='ignorar',todos=False,cancelar=None,prazo=20):
    L=GLib.MainLoop(); r={}; perg=[]
    t=A.Tarefa(tipo,[G(o) if not isinstance(o,Gio.File) else o for o in orig],G(dest) if dest else None)
    def conf(o,d,responder): perg.append(o.get_basename()); responder(resp,todos)
    def prog(f,tot,at):
        if cancelar and f>0: t.cancelar()
    def fim(f,e,c): r.update(f=f,e=e,c=c); L.quit()
    GLib.timeout_add_seconds(prazo,lambda:(r.setdefault('e',['PRAZO']),L.quit()) and False)
    t.iniciar(prog,conf,fim); L.run(); r['perg']=perg; return r
def novo(n):
    p=T/n; p.mkdir(); return p
def cria(p,**k):
    for n,v in k.items(): (p/n).write_bytes(v if isinstance(v,bytes) else v.encode())
try:
    for D,rot in ((None,'mesmo disco'),(X,'outro disco')):
        for tipo in ('copiar','mover'):
            b=novo(f'{tipo}-{rot}'.replace(' ','_')); o=b/'o'; d=(D/b.name if D else b/'d'); o.mkdir(); d.mkdir()
            p=o/'pasta'; (p/'sub'/'vazia').mkdir(parents=True); (p/'á é.txt').write_text('oi'); (p/'sub'/'g.bin').write_bytes(os.urandom(3_000_000)); os.symlink('/etc',p/'link'); os.symlink('nada',p/'quebrado'); (p/'.oculto').write_text('x'); (p/'zero').touch(); os.chmod(p/'zero',0o755)
            a=arv(p); r=rod(tipo,[p],d); ck(f'{tipo} arvore {rot}',arv(d/'pasta')==a and not r['e'],r['e']); ck(f'{tipo} origem {rot}',p.exists()==(tipo=='copiar')); ck(f'{tipo} modo {rot}',os.access(d/'pasta/zero',os.X_OK))
            ck('etc intacto',os.path.exists('/etc/passwd'))
            for resp,esp in (('ignorar','velho'),('substituir','novo'),('manter_ambos','velho'),('cancelar','velho')):
                cria(o,c='novo'); cria(d,c='velho'); n0=set(os.listdir(d)); r=rod(tipo,[o/'c'],d,resp); ex=set(os.listdir(d))-n0
                ck(f'{tipo} conflito {resp} {rot}',(d/'c').read_text()==esp and r['perg']==['c'],(r,os.listdir(d)))
                ck(f'{tipo} {resp} origem {rot}',(o/'c').exists()==(tipo=='copiar' or resp in('ignorar','cancelar')))
                if resp=='manter_ambos': ck(f'{tipo} ambos {rot}',len(ex)==1 and (d/ex.pop()).read_text()=='novo')
                else: ck(f'{tipo} sem sobras {resp} {rot}',not ex,ex)
            # mesclar pastas
            m=o/'m'; m.mkdir(); cria(m,a='1',b='2'); n=d/'m'; n.mkdir(); cria(n,b='antigo',z='fica'); r=rod(tipo,[m],d,'ignorar')
            ck(f'{tipo} mescla {rot}',{k.name:k.read_text() for k in n.iterdir()}=={'a':'1','b':'antigo','z':'fica'},r); 
            if tipo=='mover': ck(f'mescla nao perde b {rot}',(m/'b').exists() and (m/'b').read_text()=='2')
            # cancelar no meio
            g=o/'grande'; g.write_bytes(b'z'*150_000_000 if D else b'z'*150_000_000); r=rod(tipo,[g],d,cancelar=True)
            ck(f'{tipo} cancelar {rot}',(g.exists() and g.stat().st_size==150_000_000) or (tipo=='mover' and (d/'grande').stat().st_size==150_000_000),r); ck(f'{tipo} cancelar sobras {rot}',not [x for x in os.listdir(d) if 'copiando' in x],os.listdir(d)); (g.exists() and g.unlink()); (d/'grande').exists() and (d/'grande').unlink()
            # arquivo x pasta de mesmo nome
            (o/'q').write_text('arq'); (d/'q').mkdir(); (d/'q'/'dentro').write_text('vale'); r=rod(tipo,[o/'q'],d,'substituir'); ck(f'{tipo} arquivo sobre pasta nao apaga {rot}',(d/'q'/'dentro').exists() and (o/'q').exists() ,(r,arv(d)))
            shutil.rmtree(d,ignore_errors=True)
    b=novo('dentro'); (b/'a'/'s').mkdir(parents=True); cria(b/'a',f='1'); a=arv(b)
    for t in('copiar','mover'): r=rod(t,[b/'a'],b/'a'/'s'); ck(f'{t} dentro de si',arv(b)==a and r['e'],r)
    r=rod('mover',[b/'a'],b); ck('mover mesma pasta',arv(b)==a,r)
    os.symlink(b/'a'/'s',b/'atalho'); r=rod('mover',[b/'a'],b/'atalho'); ck('mover dentro via link',(b/'a'/'f').exists(),r)
    b=novo('copias'); cria(b,**{'x.tar.gz':'1','r.txt':'2'}); [rod('copiar',[b/'r.txt'],b) for _ in range(2)]; ck('nomes de copia',{'r - Copia.txt','r - Copia (2).txt'}<=set(os.listdir(b)),os.listdir(b))
    # permissao: um falha, outro segue
    b=novo('perm'); o=b/'o'; d=b/'d'; o.mkdir(); d.mkdir(); cria(o,ruim='s',bom='b'); os.chmod(o/'ruim',0); r=rod('copiar',[o/'ruim',o/'bom'],d); ck('falha parcial',(d/'bom').exists() and not (d/'ruim').exists() and len(r['e'])==1 and (o/'ruim').exists(),r); print('  msg:',r['e'])
    r=rod('mover',[o/'ruim'],X); ck('mover ilegivel outro disco',(o/'ruim').exists(),r)
    os.chmod(d,0o555); r=rod('mover',[o/'bom'],d); ck('destino so leitura',(o/'bom').exists(),r); os.chmod(d,0o755)
    # excluir nao segue link
    b=novo('exc'); (b/'fora').mkdir(); cria(b/'fora',v='1'); (b/'p').mkdir(); os.symlink(b/'fora',b/'p'/'l'); r=rod('excluir',[b/'p']); ck('excluir nao segue link',(b/'fora'/'v').exists() and not (b/'p').exists(),r)
    # renomear
    b=novo('ren'); cria(b,a='A',b='B')
    for n in('b','','/','.','..','x/y','  '):
        try: A.renomear(G(b/'a'),n); ck(f'renomear {n!r} recusado',False)
        except Exception as e: ck('ren intacto',(b/'b').read_text()=='B' and (b/'a').exists())
    A.renomear(G(b/'a'),'ç novo.txt'); ck('renomear',(b/'ç novo.txt').read_text()=='A'); print('  desfazer:',A.desfazer()); ck('desfazer renomear',(b/'a').exists())
    A.renomear(G(b/'a'),'A'); ck('so maiuscula',(b/'A').exists())
    ck('nova pasta',[A.criar_pasta(G(b)).get_basename() for _ in range(2)]==['Nova pasta','Nova pasta (2)']); A.criar_texto(G(b)); l=A.criar_atalho(G(b/'b')); ck('atalho',os.path.islink(l.get_path()) and pathlib.Path(l.get_path()).read_text()=='B')
    # desfazer mover nao sobrescreve
    b=novo('desf'); (b/'d').mkdir(); cria(b,k='1'); rod('mover',[b/'k'],b/'d'); cria(b,k='outro'); print('  ',A.desfazer()); ck('desfazer nao sobrescreve',(b/'k').read_text()=='outro' and any(q.read_text()=='1' for q in b.rglob('k*') if q.is_file()))
    # lixeira e restaurar (arquivo proprio)
    nome=f'exp-teste-{os.getpid()}.txt'; cria(b,**{nome:'lixo'}); r=rod('lixeira',[b/nome]); ck('lixeira',not (b/nome).exists() and not r['e'],r); time.sleep(1.5)
    it=[]; L=GLib.MainLoop(); A.listar(Gio.File.new_for_uri('trash:///'),Gio.Cancellable(),lambda l:it.extend(l),lambda e:L.quit()); L.run(); meu=[i for i in it if i.nome==nome]; ck('listar lixeira',len(meu)==1)
    if meu: cria(b,**{nome:'ocupado'}); r=rod('restaurar',[meu[0].gfile]); print('  restaurar ocupado:',r); r2=(b/nome).read_text(); ck('restaurar nao sobrescreve',r2=='ocupado'); (b/nome).unlink(); 
    if meu and meu[0].gfile.query_exists(): r=rod('restaurar',[meu[0].gfile]); ck('restaurar',(b/nome).exists() and (b/nome).read_text()=='lixo',r)
    # --- desfazer nao pode destruir o que ja existia (achados do revisor) ---
    b=novo('undo'); o=b/'o'; d=b/'d'; (o/'Fotos').mkdir(parents=True); (d/'Fotos').mkdir(parents=True); cria(o/'Fotos',nova='n'); cria(d/'Fotos',antiga='a')
    rod('copiar',[o/'Fotos'],d); A.desfazer(); ck('undo copia mesclada preserva antigas',(d/'Fotos'/'antiga').exists(),arv(d))
    cria(o,s='novo'); cria(d,s='velho'); rod('copiar',[o/'s'],d,'substituir'); A.desfazer(); ck('undo copia substituida nao some',(d/'s').exists())
    cria(o,e='1'); rod('copiar',[o/'e'],d); (d/'e').write_text('editado depois'); A.desfazer(); ck('undo copia editada fica',(d/'e').exists())
    (o/'np').mkdir(); cria(o/'np',i='1'); rod('copiar',[o/'np'],d); cria(d/'np',extra='meu'); A.desfazer(); ck('undo pasta com acrescimo fica',(d/'np'/'extra').exists())
    (o/'nq').mkdir(); cria(o/'nq',i='1'); rod('copiar',[o/'nq'],d); u=A.desfazer(); ck('undo copia simples',not (d/'nq').exists() and (o/'nq'/'i').exists(),u)
    f=A.criar_texto(G(b)); pathlib.Path(f.get_path()).write_text('trabalho'); A.desfazer(); ck('undo criar editado fica',pathlib.Path(f.get_path()).exists())
    f=A.criar_pasta(G(b)); (pathlib.Path(f.get_path())/'x').touch(); A.desfazer(); ck('undo pasta cheia fica',pathlib.Path(f.get_path(),'x').exists())
    cria(b,**{nome:'v1'}); rod('lixeira',[b/nome]); time.sleep(1.1); cria(b,**{nome:'v2'}); rod('lixeira',[b/nome]); time.sleep(1.5); u=A.desfazer(); ck('undo lixeira mais recente',(b/nome).exists() and (b/nome).read_text()=='v2',u)
    (b/nome).exists() and (b/nome).unlink()
    cria(b,k2='1'); (X/'u').mkdir(); rod('mover',[b/'k2'],X/'u'); u=A.desfazer(); ck('undo mover entre discos',(b/'k2').exists() or (X/'u'/'k2').exists(),u); print('  ',u)
    # pasta sobre arquivo com falha/ok
    (o/'w').mkdir(); cria(o/'w',i='1'); cria(d,w='arquivo'); cria(o,ultimo='u'); r=rod('copiar',[o/'w',o/'ultimo'],d,'substituir',True); ck('pasta sobre arquivo e segue',(d/'ultimo').exists() and (d/'w').exists(),r)
    (b/f'{nome}-dir'/'sub').mkdir(parents=True); (b/f'{nome}-dir'/'sub'/'f').write_text('1'); rod('lixeira',[b/f'{nome}-dir']); time.sleep(1.5)
    ur=[i.split('\t')[0] for i in os.popen('gio trash --list').read().splitlines() if i.endswith(f'{nome}-dir')]; r=rod('excluir',[Gio.File.new_for_uri(ur[0])]) if ur else {'e':'nao foi p/ lixeira'}; time.sleep(.5)
    ck('excluir pasta da lixeira',not r['e'] and f'{nome}-dir' not in os.popen('gio trash --list').read(),r)
    # limpeza dos meus itens na lixeira
    for i in os.popen('gio trash --list').read().splitlines():
        u,_,orig=i.partition('\t')
        if orig.startswith(str(T)): Gio.File.new_for_uri(u).delete(None)
    # listar grande
    b=novo('muitos'); [ (b/f'{i:05}.jpg').touch() for i in range(5000)]; it=[]; t=time.time(); A.listar(G(b),Gio.Cancellable(),lambda l:it.extend(l),lambda e:L.quit()); L.run(); ck('listar 5000',len(it)==5000); print('  listar 5000: %.2fs'%(time.time()-t))
finally:
    shutil.rmtree(T,ignore_errors=True); shutil.rmtree(X,ignore_errors=True)
print(f'passou {ok}, falhou {ruim}')
