# Chat de IA dentro do Rayforge (addon "laser_ia")
Rayforge 1.14 roda em Flatpak (Python 3.13, GTK 4.20, libadwaita), SEM acesso ao resto do computador. Codigo-fonte dele, so para
consulta: ref/rayforge. Exemplo real de projeto: laser/EXEMPLO-projeto.json. Textos em portugues do Brasil. Notebook fraco: nada de polling.
Tres partes, cada uma so com seus arquivos:
- PONTE  laser/win11-laser-ia (Python 3.12 do sistema, so gi/Gio/GLib): roda FORA do Flatpak e chama os CLIs.
- NUCLEO laser/addon/laser_ia/ficha.py: exporta o projeto para uma ficha simples e aplica as mudancas.
- PAINEL laser/addon/rayforge-addon.yaml, laser/addon/laser_ia/{__init__,frontend,painel,cliente}.py: interface e cliente D-Bus.

## SEGURANCA (obrigatorio)
1. Nada aqui jamais envia, enquadra, move, liga ou conecta a maquina; nem chama machine_cmd, driver, on_send/on_frame, jog, foco.
2. A IA nao tem terminal, rede nem navegador: so le/edita arquivos na pasta de trabalho.
3. So campos da ficha sao aplicados. Operacao de tipo fora da lista e recusada; as existentes de outro tipo (ex.: CommandStep) saem como
   "somente_leitura": true e nunca sao alteradas, criadas ou removidas.
4. Limites: potencia 0..100 %, velocidades >0 e <= max da maquina, passadas 1..20, medidas 0.1..5000 mm, posicao -5000..5000,
   no maximo 200 pecas novas, arquivo SVG novo <= 5 MB. Numero invalido/NaN/bool = mudanca recusada com motivo, sem abortar as outras.

## D-Bus (barramento de sessao)
nome br.win11.LaserIA, objeto /br/win11/LaserIA, interface br.win11.LaserIA. Ativado sob demanda por servico .service; encerra sozinho
apos 120 s sem pedido em andamento.
- Estado() -> s   JSON {"claude":{"instalado":bool,"conectado":bool},"antigravity":{"instalado":bool,"conectado":bool}}
- Enviar(s motor, s nivel, s trabalho, s pergunta, s sessao) -> s id    motor: claude|antigravity; nivel: rapido|melhor; sessao "" = nova
- Cancelar(s id)
- Entrar(s motor)  abre xfce4-terminal com o login do CLI (claude: "auth login"; antigravity: "agy login")
- sinal Evento(s id, s tipo, s json): tipo "sessao" {"sessao":..}, "acao" {"texto":"Lendo a ficha"}, "texto" {"delta":".."},
  "fim" {"ok":bool,"cancelado":bool,"precisa_entrar":bool,"erro":"texto amigavel","resposta":"texto completo"} (exatamente um "fim" por id, sempre)
Emita o sinal so depois de devolver o id (idle).
PONTE: trabalho deve ser, apos realpath, subpasta direta de ~/.var/app/org.rayforge.rayforge/data/ia-chat/ e existir; senao erro D-Bus.
Um pedido por trabalho por vez. sessao validada por ^[A-Za-z0-9_-]{8,64}$. Pergunta ate 20000 caracteres, enviada por argumento/entrada
padrao, nunca por shell. Processo em grupo proprio (start_new_session) e cancelamento mata o grupo (TERM, 3 s, KILL). Limite de 10 min.
Leitura assincrona das linhas (Gio.DataInputStream sobre stdout, ou thread + GLib.idle_add); stderr guardado (ultimos 4 KB), sem deadlock.
claude: o binario mais novo entre ~/.local/bin/claude e ~/.config/Claude/claude-code/*/*/claude. Comando:
 claude -p --output-format stream-json --verbose --include-partial-messages --permission-mode acceptEdits --tools Read,Edit,Write,Glob,Grep
 --strict-mcp-config --setting-sources "" --append-system-prompt <INSTRUCAO> --model sonnet|opus [--resume sessao]  (pergunta pelo stdin)
 eventos: {"type":"system","subtype":"init","session_id"}, {"type":"stream_event","event":{"type":"content_block_delta","delta":{"type":"text_delta","text"}}},
 {"type":"assistant","message":{"content":[{"type":"tool_use","name","input"}]}}, {"type":"result","is_error","result","session_id"}. Estado: "claude auth status" (JSON loggedIn).
antigravity: ~/.local/bin/agy -p <INSTRUCAO + pergunta> --model gemini-helium-medium|gemini-4-neon-medium --effort medium --mode accept-edits
 --output-format stream-json --disable-slash-commands --settings <JSON permissions.allow read_file(T), read_file(T/**), write_file(T/**)>
 (--new-project na sessao nova; --conversation sessao para continuar). NUNCA --dangerously-skip-permissions. Formato real em
 laser/EXEMPLO-agy-stream.jsonl. conectado = instalado (erro de login detectado no fim -> precisa_entrar).
INSTRUCAO: a IA ajuda no projeto de corte/gravacao a laser aberto no Rayforge; leia LEIA.md e ficha.json; faca o pedido editando so ficha.json,
 desenhos/ e novos/; use so ferramentas de ler e editar arquivos, nunca comandos; nao liga nem move a maquina; responda curto, em portugues, sem caminhos
 nem links de arquivo, dizendo o que mudou; se for so uma pergunta, responda sem editar; se faltar informacao essencial, pergunte.
 Links markdown file:// no texto viram so o rotulo (atencao: chegam partidos em varios deltas; limpar na "resposta" final basta).
"acao" amigavel: ficha.json lida -> "Lendo o projeto"; ficha editada -> "Alterando o projeto"; svg em novos -> "Desenhando <nome>"; resto "Trabalhando...".

## Pasta de trabalho  <dados>/ia-chat/<uuid>/   (<dados> = GLib.get_user_data_dir())
 LEIA.md (explica a ficha a IA), ficha.json, ficha-original.json (copia fora do alcance: guardar em memoria, nao em disco), desenhos/<id>.svg, novos/*.svg
ficha.json:
{"mesa_mm":{"largura":300,"altura":300},"maquina":{"nome":"..","velocidade_max_mm_min":6000,"potencia_w":10},
 "observacao":"origem 0,0 no canto inferior esquerdo; x para a direita, y para cima; medidas em mm; x_mm/y_mm = canto inferior esquerdo da peca",
 "camadas":[{"id":"..","nome":"..","visivel":true,"cor":"#00ccff",
   "operacoes":[{"id":"..","tipo":"ContourStep","tipo_nome":"Contorno","nome":"..","ativa":true,"velocidade_corte":500,"velocidade_deslocamento":5000,"potencia_pct":80,"passadas":1,"ar":false}],
   "pecas":[{"id":"..","nome":"..","x_mm":0,"y_mm":0,"largura_mm":59.2,"altura_mm":39.2,"angulo_graus":0,"desenho":"desenhos/<id>.svg"}]}],
 "novas_pecas":[]}
A IA pode: mudar campos; apagar peca/operacao/camada da lista; mover peca entre camadas (mudando de lista); criar camada ou operacao SEM "id"
(tipo permitido); pedir desenho novo em novas_pecas: {"arquivo":"novos/estrela.svg","camada":"<nome ou id>","x_mm":..,"y_mm":..,"nome":".."}
(tamanho vem do SVG, com width/height em mm); alterar desenho: escrever novos/x.svg e por em novas_pecas com "substitui":"<id da peca>".
Campo ausente = sem mudanca. id desconhecido = recusado. "camadas" ausente, vazio, ou JSON invalido = nada e aplicado e erro claro.

## NUCLEO ficha.py (sem Gtk; tudo na thread principal)
exportar(editor, pasta: Path) -> dict            cria os arquivos e devolve a ficha original
propor(editor, original: dict, pasta: Path) -> Plano     le e valida; nao altera nada. Plano: .mudancas (lista de textos curtos em pt-BR,
   ex.: "Contorno: potencia 80% -> 65%"), .recusadas (textos com motivo), .vazio (bool), .erro (str|None), dados internos
conflito(editor, original) -> bool               o projeto mudou desde a exportacao (compare a ficha gerada agora com a original)
aplicar(editor, plano, ao_terminar)              aplica tudo em UMA transacao do history_manager (Ctrl+Z desfaz de uma vez) usando comandos com desfazer
   (ChangePropertyCommand com setter_method_name, DictItemCommand, ReorderListCommand, ListItemCommand, transform, MoveItems...).
   ao_terminar(erro|None, comando|None). SVG novos: importar com o importador do proprio Rayforge em segundo plano ANTES da transacao (ver
   FileCmd._load_file_async, _commit_items e afins) e inserir os itens dentro da mesma transacao. Falha em um SVG = recusado, resto segue.
desenhos/<id>.svg: contorno da peca em mm (get_world_geometry ou natural), y do SVG para baixo, no maximo 300 KB cada; se for foto/imagem ou grande demais, "desenho":null.
Passadas = transformer MultiPassTransformer em per_step_transformers_dicts (passes; habilitar quando >1); omitir o campo se nao existir.
Potencia: step.power e fracao 0..1. Tipos permitidos: os Step de laser_essentials (contorno, raster, frame, shrinkwrap, offset fill, wavefront), menos teste de material;
criar com step_registry.get(tipo).create(editor.context). Nao apagar a ultima camada.

## PAINEL
Hooks: main_window_ready(main_window), register_actions (acao "laser_ia_painel", menu tools e barra, atalho <Ctrl><Shift>i, icone existente), on_unload desfaz tudo.
Painel a DIREITA da janela inteira, recolhivel, 340 px, sem cobrir a area de desenho: reparentar com cuidado o filho de main_window.toast_overlay
num Gtk.Paned horizontal (ou equivalente) e restaurar em on_unload. A janela tem 1366x768: precisa caber; o painel inferior continua usavel.
Cabecalho "Assistente", combo Claude Code/Antigravity, combo Rapido/Melhor, botao nova conversa, fechar. Conversa em baloes (usuario a direita), texto com
quebra e selecionavel, sem markup vindo da IA (set_text; aceitar **negrito** so se escapado). Mostrar "acao" enquanto trabalha com spinner e botao Parar.
Entrada multilinha: Enter envia, Shift+Enter nova linha. Vazio: 3 sugestoes clicaveis. Escolhas lembradas em <dados>/ia-chat/preferencias.json.
Fluxo: exportar -> Enviar -> eventos -> fim -> propor -> se conflito, avisar e perguntar se aplica -> aplicar -> balao com a lista de mudancas, recusadas e botao
Desfazer (so ativo enquanto aquele comando for o ultimo do historico). Um pedido por vez. Projeto trocado no meio = descartar com aviso.
A sessao continua entre perguntas do mesmo motor na mesma conversa e mesma pasta; ficha reexportada a cada pergunta. Pastas ia-chat com mais de 7 dias: apagar ao abrir
(so subpastas com nome uuid). Nao conectado -> cartao com botao "Entrar" (chama Entrar) e "Ja entrei" (reconsulta Estado). Ponte ausente -> mensagem clara.
cliente.py: Gio.DBusConnection assincrono (nunca *_sync na interface), assinatura do sinal filtrada pelo id, inclusive evento chegado antes do id.
Rodape fixo: "A IA altera o projeto, mas nunca liga o laser. Confira antes de cortar."
