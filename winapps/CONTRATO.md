# Programas do Windows com um clique

Objetivo: baixar um .exe/.msi, dar dois cliques, instalar e usar pelo Menu Iniciar, como no Windows.
Alvo: Linux Mint 22 XFCE, Wine 9.0 do Ubuntu, Python 3.12 + GTK3 (PyGObject), notebook fraco (2 núcleos, 3,6 GB). Nada residente em memória.
Vale para qualquer programa; nada específico de um só.

## Arquivos (todos em winapps/)
1. `win11-abrir-programa` (Python, executável): `win11-abrir-programa ARQUIVO`
   - .deb: abre no captain (`captain ARQUIVO`). .AppImage: pergunta, dá +x e executa. .flatpakref: `flatpak install --user --from`, com confirmação.
   - .exe/.msi/.bat/.lnk: Wine. .msi via `wine msiexec /i`; .lnk/.bat via `wine start /unix`. Pasta de trabalho = pasta do arquivo.
   - Tipo decidido pelo conteúdo (MZ, OLE, ELF, ar), não só pela extensão.
   - Arquivo vindo de Downloads ou que pareça instalador: diálogo estilo Windows "Deseja abrir este arquivo?" com nome, editor (se der para ler da versão do PE) e o aviso de que programas de fora da loja podem conter vírus. Botões Executar/Cancelar, foco em Cancelar. Programa já instalado abre direto, sem diálogo.
   - Primeira vez: prepara o prefixo com uma janela "Preparando para programas do Windows..." sem travar a interface.
   - Se o Wine não existir: mensagem dizendo para rodar `sudo bash ~/.local/share/win11-programas/app/preparar-programas.sh`.
   - Se o programa falhar ao abrir (código != 0 em menos de 10 s): mensagem clara em português, com botão para ver o registro em ~/.cache/win11-programas/ (últimos 5 registros, no máximo 1 MB cada).
   - Drivers (.sys/.inf), antivírus e programas ARM/16 bits: explicar que não funcionam no Linux.
2. `preparar-prefixo.sh` (idempotente, com versão gravada em arquivo): prefixo próprio `~/.local/share/win11-programas/prefixo`, 64 bits com suporte a 32.
   - Isolamento: remover a unidade Z: e as pastas do usuário ligadas ao HOME, exceto Downloads, Documentos e Área de Trabalho (perfil do usuário no prefixo). O instalador em outra pasta deve funcionar mesmo assim (criar unidade temporária só para a pasta do arquivo e remover depois).
   - Visual: tema claro, fonte Segoe UI substituída por fonte livre instalada, suavização de fonte ligada, DPI igual ao do XFCE. Tahoma, MS Shell Dlg, Arial etc. por FontSubstitutes/Replacements para fontes livres.
   - `winemenubuilder` ATIVO para criar atalhos de menu e da Área de Trabalho, mas SEM associar tipos de arquivo ao Wine (não roubar .txt, .html, .pdf).
   - Instalar em C:\windows\Fonts a fonte de símbolos do item 3 e registrá-la.
3. `gerar_fontes_simbolos.py` (fontTools): gera `Wingdings`, `Webdings` (o que der) e `Symbol` a partir de Noto Sans Symbols/Symbols2 e outras fontes livres de /usr/share/fonts.
   - Bug real: programas desenham ícones com caracteres de Wingdings (ex.: 'J' carinha feliz, 'K' neutra, 'L' triste, setas, vistos, círculos); sem a fonte certa somem ou viram letra.
   - cmap de símbolo (3,0) em 0xF020-0xF0FF E também (1,0); OS/2 com bit de code page de símbolos (31) e usWinAscent/Descent corretos; tabela completa de Wingdings para Unicode, 0x20 a 0xFF. Listar os que não têm glifo; nunca trocar por glifo errado em silêncio.
   - Noto tem Reserved Font Name? verificar e documentar; licença OFL do derivado em `FONTES-LICENCA.txt`. NUNCA usar nem copiar fonte da Microsoft.
4. `atalhos.py`: depois de instalar, ajusta os .desktop criados pelo Wine: ícone na maior resolução (wrestool/icotool), nome limpo, tira "Uninstall"/"Readme" do menu, StartupWMClass para a barra mostrar o ícone certo, sem duplicados na Área de Trabalho, e marca como confiável (metadata::xfce-exe-checksum) SÓ os que ele mesmo criou.
5. `programas_windows.py`: biblioteca `listar()` -> [{id,nome,editor,versao,tamanho,icone,desinstalar}] lendo as chaves Uninstall de system.reg/user.reg sem iniciar o Wine, e `desinstalar(id)`. Integrar em ../settings-lib/app_programas.py: aparecem na mesma lista de Programas e Recursos, com desinstalar funcionando.
6. `instalar-winapps.sh` / `remover-winapps.sh` (sem sudo): copiam para ~/.local/share/win11-programas/app e ~/.local/bin; criam o .desktop e as associações de .exe/.msi/.lnk/.bat (guardando a associação anterior para restaurar). O remover NÃO apaga o prefixo com os programas do usuário sem perguntar.

## Regras
- Nunca shell=True nem texto de arquivo dentro de comando de shell. Nomes com espaço, acento e aspas devem funcionar.
- Nunca executar nada só por selecionar ou listar.
- Nunca sudo. Não editar nada fora de winapps/, exceto app_programas.py e remover_app.py em settings-lib/.
- Mensagens ao usuário em português do Brasil, simples.
