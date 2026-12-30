[English](README.en.md) | **Português (Brasil)**

# MintPane

**O visual e o jeito de usar que você já conhece do Windows, com a leveza do Linux.**

O MintPane transforma o **Linux Mint XFCE** em um sistema familiar e leve, feito para PCs e notebooks mais fracos. É para quem não quer aposentar um computador que ainda funciona e para quem está trocando o Windows pelo Linux e quer se sentir em casa desde o primeiro dia.

![Linux Mint 22](https://img.shields.io/badge/Linux_Mint-22-87CF3E?style=flat-square&logo=linuxmint&logoColor=white)
![XFCE 4.18](https://img.shields.io/badge/XFCE-4.18-2284F2?style=flat-square&logo=xfce&logoColor=white)
![Python 3 + GTK 3](https://img.shields.io/badge/Python_3_+_GTK_3-3776AB?style=flat-square&logo=python&logoColor=white)
![Wine 9](https://img.shields.io/badge/Wine-9-722F37?style=flat-square)
![Licença MIT](https://img.shields.io/badge/licença-MIT-blue?style=flat-square)
![PRs bem-vindos](https://img.shields.io/badge/PRs-bem--vindos-brightgreen?style=flat-square)

![Área de trabalho com o MintPane](docs/img/area-de-trabalho.webp)

> **Testado em:** Linux Mint 22.3 XFCE, em um notebook com Intel Celeron N3350 (2 núcleos), 4 GB de RAM (3,6 GB utilizáveis), SSD e tela de 1366×768. É nele que o projeto roda todos os dias. Ainda é experimental: em outro computador, comece pelo `./instalar.sh --teste`, que mostra tudo sem alterar nada.

## Destaques

- **Menu Iniciar em cerca de 0,1 segundo**, com busca de programas, configurações e arquivos.
- **Explorador de Arquivos próprio**, com abas, Este Computador, miniaturas e desfazer.
- **Configurações de verdade:** 10 categorias e 37 telas em português, do Wi-Fi à impressora.
- **Abre `.exe` e `.msi` com dois cliques**, com aviso de segurança antes.
- **Atalhos que você já sabe de cor:** Win, Win+E, Win+V, Win+., Win+Shift+S, Ctrl+Shift+Esc.
- **Gerenciador de Tarefas próprio:** processos, gráficos de desempenho e programas de inicialização.
- **Leve:** memória compactada, navegador econômico e poucos processos próprios rodando em segundo plano.
- **Volta atrás:** faz cópia de segurança antes de mudar e tem um comando para restaurar.

---

## Tudo o que ele faz

### Menu Iniciar

![Menu Iniciar com busca](docs/img/menu.webp)

- Abre com a tecla **Win**, com **Win+S** ou pelo botão da barra. Fica pronto desde o login, por isso aparece quase na hora.
- **Busca enquanto você digita:** programas, telas de configuração e arquivos recentes. Ignora acentos e, se não achar nada, oferece a pesquisa na web.
- **Aplicativos fixados:** fixe e desafixe com o botão direito.
- **Recomendados:** os últimos arquivos abertos (dá para desligar).
- **Todos os aplicativos** em lista, com programas novos aparecendo sozinhos.
- Foto e nome da conta, e botão de energia com bloquear, suspender, reiniciar e desligar.

### Explorador de Arquivos

![Explorador de Arquivos](docs/img/explorador.webp)

- **Este Computador** com as pastas principais e o espaço livre de cada disco. Abre com **Win+E**.
- **Abas**, caminho clicável, painel lateral e pesquisa dentro da pasta.
- **Detalhes ou ícones** médios, grandes e extra grandes, com miniaturas das imagens.
- Copiar, recortar, colar, renomear e excluir com os atalhos de sempre, e **Ctrl+Z para desfazer**.
- Janela de progresso nas cópias e pergunta de **substituir ou ignorar** quando o arquivo já existe.
- **Lixeira** com restaurar e esvaziar.
- Botão direito com **Abrir com**, **Compactar**, **Extrair Tudo**, **Copiar como caminho** e **Propriedades** com aba de segurança.
- Pendrives e HDs externos com botão de ejetar.
- Tipos de arquivo com nomes conhecidos e datas no formato brasileiro.

### Configurações

![Configurações](docs/img/configuracoes.webp)

Um aplicativo no estilo do Windows, com pesquisa, para não precisar procurar opções espalhadas pelo Linux:

| Categoria | O que dá para ajustar |
| --- | --- |
| **Sistema** | Tela, brilho e vários monitores; som de saída, microfone e volume por programa; notificações e Não perturbe; energia, tampa e saúde da bateria; armazenamento e limpeza; encaixe de janelas e áreas de trabalho |
| **Bluetooth e dispositivos** | Parear aparelhos; impressoras, scanners e fila de impressão; mouse; touchpad; teclado; pendrives e abertura automática |
| **Rede e internet** | Wi-Fi e redes salvas; cabo; IP e DNS; modo avião; ponto de acesso; VPN; firewall; diagnóstico de rede |
| **Personalização** | Papel de parede; tema claro ou escuro; ícones e ponteiro; tamanho e alinhamento da barra; menu Iniciar; tela de bloqueio; fontes |
| **Aplicativos** | Programas instalados, programas padrão e loja |
| **Contas** | Foto, senha e contas para outras pessoas da casa |
| **Hora e idioma** | Relógio automático, fuso horário, idioma e formatos |
| **Acessibilidade** | Texto maior, alto contraste, lupa e teclado virtual |
| **Atualização** | Atualizações do sistema e drivers |
| **Sobre** | Dados reais do computador |

### Gerenciador de Tarefas

| Processos | Desempenho |
|:---:|:---:|
| ![Processos](docs/img/tarefas.webp) | ![Desempenho](docs/img/desempenho.webp) |

- **Processos:** aplicativos e segundo plano separados, com CPU, memória e disco de cada um. Os vários processos de um programa aparecem somados.
- **Desempenho:** gráficos de CPU, memória, disco e rede.
- **Aplicativos de inicialização:** escolha o que abre junto com o computador.
- **Detalhes:** PID, usuário e linha de comando, com as senhas escondidas.
- **Finalizar tarefa** pede primeiro para o programa fechar, para você poder salvar, e não deixa encerrar o que é essencial ao sistema.

### Barra de tarefas e janelas

- Botão Iniciar, busca, Explorador, navegadores e Configurações sempre à mão.
- Janelas abertas agrupadas por programa, bandeja, som, bateria, relógio e notificações.
- Ícones **à esquerda ou no centro**, com altura ajustável e opção de ocultar sozinha.
- Botões da janela à direita, encaixe de janelas nas bordas e prévia no **Alt+Tab**.
- **Toque para clicar** no touchpad, já ligado.

### Programas do Windows

| Aviso antes de abrir | Programas e Recursos |
| --- | --- |
| ![Aviso ao abrir um .exe](docs/img/abrir-exe.webp) | ![Programas e Recursos](docs/img/programas.webp) |

- **`.exe`, `.msi`, `.bat` e `.lnk`** com dois cliques, usando o Wine, sem terminal.
- Identifica o arquivo pelo conteúdo, não só pelo nome, e **pede confirmação para o que vem de fora**.
- Também cuida de **`.deb`, `.AppImage` e `.flatpakref`**.
- Cria atalhos limpos, com o ícone do próprio programa.
- Explica em português quando algo não vai funcionar: driver, antivírus, programa de 16 bits ou falta do .NET.
- **Programas e Recursos** lista e desinstala programas do Linux e do Windows no mesmo lugar, e verifica antes se a remoção é segura.

### Pequenas coisas que fazem falta

| Painel de emojis | Opções de energia |
| --- | --- |
| ![Painel de emojis](docs/img/emoji.webp) | ![Opções de energia](docs/img/energia.webp) |

- **Win+V:** histórico da área de transferência, apagado ao sair.
- **Win+.** (ponto): emojis com busca em português.
- **LibreOffice com faixa de opções**, salvando em `.docx`, `.xlsx` e `.pptx`.
- **Pontos de restauração** das configurações, sem ocupar quase nada do disco.
- **Num Lock** que liga sozinho só quando há teclado externo com números.
- Telas de **inicialização e login** combinando com o resto.

### Atalhos de teclado

| Atalho | O que faz |
| --- | --- |
| **Win** ou **Win+S** | Menu Iniciar e busca |
| **Win+E** | Este Computador |
| **Win+V** | Histórico da área de transferência |
| **Win+.** | Emojis |
| **Win+Shift+S** ou **Print** | Capturar uma parte da tela |
| **Alt+Print** | Capturar a janela |
| **Win+Print** ou **Shift+Print** | Capturar a tela inteira |
| **Ctrl+Shift+Esc** | Gerenciador de Tarefas |
| **Ctrl+Alt+Delete** | Gerenciador de Tarefas e opções de energia |

*Programas do Windows, melhorias do dia a dia, otimizações e telas de inicialização são partes opcionais: você escolhe o que instalar.*

---

## Programas do Windows

O suporte a programas do Windows é opcional e fica em `winapps/`.

### Como funciona

- O instalador `winapps/preparar-programas.sh` (executado com `sudo`) instala o Wine (`wine`, `wine64`, `wine32:i386`), `icoutils` (para extrair ícones) e `python3-fonttools` (para gerar fontes de símbolos livres).
- O `winapps/instalar-winapps.sh` (sem `sudo`) copia o abridor para `~/.local/share/win11-programas/app`, cria o atalho `~/.local/bin/win11-abrir-programa` e associa `.exe`, `.msi`, `.lnk` e `.bat` guardando as associações anteriores.
- Na primeira abertura de um programa Windows, é criado um prefixo Wine de 64 bits em `~/.local/share/win11-programas/prefixo`, com fontes livres de métricas próximas (`Liberation Sans`, `Liberation Serif`, `Liberation Mono` ou `DejaVu` como reserva) e fontes de símbolos geradas localmente a partir de fontes livres instaladas no sistema.
- As associações automáticas de extensões do Wine (`.txt`, `.html`, `.pdf` etc.) ficam desligadas para não bagunçar os aplicativos do Linux.
- Após instalar um programa, o `atalhos.py` limpa atalhos ruidosos (como *Uninstall* e *Readme*), extrai o maior ícone disponível e ajusta o atalho na Área de Trabalho e no menu.
- A listagem de programas instalados lê os arquivos de registro do Wine diretamente, sem abrir o Wine em segundo plano.

### Isolamento

- A unidade `Z:` (que expõe todo o sistema de arquivos Linux para programas Windows) é **removida**.
- Das pastas do perfil do usuário, ficam ligadas apenas **Downloads**, **Documentos** e **Área de Trabalho** (`Desktop`, `Documents`, `Downloads`, `Área de Trabalho`, `Documentos`). Os demais links simbólicos para a pasta pessoal são trocados por pastas vazias dentro do prefixo.
- Se você abrir um arquivo `.exe`/`.msi`/`.bat`/`.lnk` fora dessas pastas, é criada uma unidade temporária apontando apenas para a pasta daquele arquivo, removida assim que o Wine fecha.

### O que NÃO funciona

- **Jogos com antitrapaça** (sistemas que exigem acesso ao núcleo do Windows).
- **Drivers de hardware** (`.sys`, `.inf`) e **antivírus do Windows**.
- **Alguns programas que dependem do Microsoft .NET** (quando falta uma DLL como `mscoree.dll` ou `clr.dll`, o abridor avisa).
- **Programas antigos de 16 bits** ou feitos para **processadores ARM**.

---

## Leve de verdade

Os números abaixo foram medidos no notebook de referência (Celeron N3350, 3,6 GB de RAM) durante o uso normal do projeto:

| Medida | Valor | Como foi medido |
| --- | --- | --- |
| Abrir o Menu Iniciar | **0,11 s** em média (antes, cerca de 1 s) | Média de 5 aberturas |
| Menu Iniciar em espera | **32 MB**, sem usar o processador | Memória real (PSS) |
| Gerenciador de janelas (`xfwm4`) | **76 MB** | Memória real (PSS) |
| Painel completo (`xfce4-panel` + itens) | **cerca de 70 MB** | Memória real (PSS) |
| Área de trabalho (`xfdesktop`) | **24 MB** | Memória real (PSS) |
| Memória compactada (`zswap` com `lz4`) | **4,2×** em **14 microssegundos** por página de 4 KB | Amostra de **182 páginas** |
| Ícones de atualização, Bluetooth e impressora sob demanda | **cerca de 100 MB a menos** quando não há aparelho pareado nem impressora | Memória real (PSS) dos três, antes de `otimizar-bandeja.sh` |
| Tempo para ligar com `otimizar-inicio.sh` | de **58,2 s** para **53,9 s** | Uma inicialização de cada (`systemd-analyze`); varia a cada vez |
| Preparo inicial do Wine | **cerca de 40 s** (uma única vez) e **1,3 GB** em disco | Primeira criação do prefixo Wine |
| Restauração (`./restaurar.sh`) | **Volta tudo** | Testado; sobram apenas a posição dos ícones e a configuração da ferramenta de captura |

O abridor de programas (`win11-abrir-programa`) não fica residente em memória depois que o programa Windows inicia: a limpeza final é feita por um script leve (`finalizar.sh`).

---

## Instalar

### Requisitos

- **Linux Mint 22** com **XFCE 4.18 ou superior**
- `python3-gi`
- `gir1.2-gtk-3.0`
- `xfce4-settings` (`xfconf-query`)
- `wmctrl`

O próprio `./instalar.sh --teste` confere esses itens e mostra o comando `sudo apt install ...` caso falte algum.

### Ordem recomendada

```bash
# 0. Ícones (projeto separado, GPL-3.0; sem ele, os ícones atuais são mantidos)
git clone --depth 1 https://github.com/yeyushengfan258/Win11-icon-theme.git
(cd Win11-icon-theme && ./install.sh)

git clone https://github.com/WendelAMartins/mintpane.git
cd mintpane

# 1. Simula a instalação e confere requisitos (não altera nada)
./instalar.sh --teste

# 2. Aplica a interface (sem sudo; salva backup original antes de mudar)
./instalar.sh
```

#### Opções reais de `./instalar.sh`

| Opção | O que faz |
| --- | --- |
| `--sim` | Pula a pergunta de confirmação |
| `--teste` | Só verifica o ambiente e mostra o que mudaria (não altera nada) |
| `--com-winapps` | Executa também `winapps/instalar-winapps.sh` |
| `--sem-menu` | Mantém o menu atual do painel e os atalhos `Super_L` / `<Super>s` |
| `-h`, `--help` | Mostra a ajuda |

### Programas do Windows (opcional)

O Wine precisa de permissão de administrador (executado separado, com `sudo`):

```bash
# Instala Wine, icoutils e python3-fonttools (só repositórios já configurados)
sudo bash winapps/preparar-programas.sh

# Configura o abridor de .exe/.msi/.bat/.lnk para o seu usuário (sem sudo)
bash winapps/instalar-winapps.sh
```

*(Você também pode rodar a segunda etapa usando `./instalar.sh --com-winapps`.)*

### Melhorias do dia a dia (opcional)

- **Office:** faixa de opções no LibreOffice e `.docx`, `.xlsx` e `.pptx` como formatos padrão.
- **Win+V:** histórico da área de transferência (até 25 textos, apagado ao sair).
- **Win+.** (ponto): painel de emojis com busca em português.
- **Ctrl+Shift+Esc:** Gerenciador de Tarefas.
- **Num Lock:** liga ao entrar só quando há teclado externo USB ou Bluetooth com números.
- **Pontos de restauração:** em Configurações > Recuperação. Guardam configurações, não o sistema nem seus arquivos.

```bash
sudo bash melhorias/preparar-melhorias.sh
```

```bash
bash melhorias/instalar-melhorias.sh
```

Com o LibreOffice fechado:

```bash
python3 melhorias/office.py
```

Para desfazer: `python3 melhorias/office.py --desfazer` e `bash melhorias/instalar-melhorias.sh --desfazer`.

### Otimizações para pouca memória e CPU fraca (opcional)

```bash
# Comprime páginas inativas na memória (zswap + lz4 + zsmalloc), limita os
# registros do journald e aplica políticas recomendadas no Chrome/Chromium/Brave/Edge
# (economia de memória e sem rodar em segundo plano)
sudo bash otimizar/otimizar-sistema.sh

# Sem sudo: desativa vídeo AV1 no Firefox quando o processador não decodifica AV1 por hardware
bash otimizar/otimizar-usuario.sh

# Sem sudo: só abre os ícones de Bluetooth e impressora se houver aparelho pareado ou impressora,
# e troca o ícone de atualizações por um aviso a cada 12 h (vale no próximo login)
bash otimizar/otimizar-bandeja.sh

# Com sudo: desliga serviços sem uso e reduz a espera do GRUB para 3 s
sudo bash otimizar/otimizar-inicio.sh
```

O `otimizar-inicio.sh` roda `update-grub`; se ele falhar ou o menu perder alguma opção, o menu anterior volta. Com dois sistemas no computador, você passa a ter 3 segundos para escolher.

Se instalar uma impressora ou um modem depois, rode `sudo bash otimizar/otimizar-inicio.sh --desfazer` e aplique de novo. O ícone da impressora volta sozinho no próximo login.

### Telas de inicialização e login (opcional)

```bash
sudo bash sistema/instalar-sistema.sh
```

Não altera `/etc/default/grub`, não roda `update-grub`, não muda login automático nem senhas. O backup original fica em `/var/backups/win11-visual/original`.

---

## Voltar ao que era

### Interface principal

```bash
./restaurar.sh
```

Aceita `--sim` para pular a confirmação. Antes de restaurar, uma cópia do estado atual é salva em `~/.local/share/win11-backup/antes-de-restaurar`. O backup original em `~/.local/share/win11-backup/original` nunca é sobrescrito.

No teste de restauração, volta tudo ao estado original — sobrando apenas a **posição dos ícones** e a **configuração da ferramenta de captura**.

### Programas do Windows (`winapps`)

```bash
bash winapps/remover-winapps.sh
```

Remove o abridor, o atalho e restaura as associações de arquivo anteriores (sem `sudo`). **Não** apaga os programas instalados em `~/.local/share/win11-programas/prefixo` sem perguntar antes.

### Otimizações (`otimizar`)

```bash
# Desfaz zswap, vm.page-cluster, limite do journald e políticas do Chrome/Chromium/Brave/Edge
sudo bash otimizar/otimizar-sistema.sh --desfazer

# Desfaz o ajuste de AV1 no Firefox (feche o Firefox antes)
bash otimizar/otimizar-usuario.sh --desfazer

# Restaura os ícones da bandeja ao início normal e remove o timer de atualizações
bash otimizar/otimizar-bandeja.sh --desfazer

# Reativa os serviços desligados e remove a espera de 3 s do GRUB
sudo bash otimizar/otimizar-inicio.sh --desfazer
```

### Telas do sistema

```bash
# Se instalou as telas de login/inicialização
sudo bash /var/backups/win11-visual/desfazer-sistema.sh
```

---

## Segurança e privacidade

- **Sem `sudo` escondido:** `./instalar.sh`, `./restaurar.sh`, `winapps/instalar-winapps.sh`, `winapps/remover-winapps.sh`, `melhorias/instalar-melhorias.sh`, `otimizar/otimizar-usuario.sh` e `otimizar/otimizar-bandeja.sh` rodam apenas dentro da sua pasta pessoal e recusam execução como root quando aplicável.
- **Passos com administrador separados:** `winapps/preparar-programas.sh`, `melhorias/preparar-melhorias.sh`, `otimizar/otimizar-sistema.sh`, `otimizar/otimizar-inicio.sh` e `sistema/instalar-sistema.sh` ficam isolados e claros.
- **Trava de segurança no `apt`:** `winapps/preparar-programas.sh` usa apenas repositórios já configurados no sistema e interrompe se a instalação fosse remover algum pacote existente.
- **O Wine não é uma barreira de segurança:** embora a unidade `Z:` seja removida, um programa malicioso do Windows ainda pode ler ou alterar arquivos em `Downloads`, `Documentos` e `Área de Trabalho`. Só execute programas em que você confia.
- **Verificação antes de abrir:** `win11-abrir-programa` identifica o tipo real do arquivo pelo conteúdo (*magic bytes*), pede confirmação para qualquer programa de fora do ambiente do Wine e não usa `shell=True`.
- **Sem telemetria:** os scripts principais não enviam dados pela internet.
- **Falhas de segurança:** não abra *issue* pública; use **Security > Report a vulnerability** no GitHub.

---

## Mapa das pastas

```text
.
├── instalar.sh            # Instalador principal (sem sudo, faz backup antes)
├── restaurar.sh           # Restaura o backup original e remove o que o instalador criou
├── aplicar.sh             # Etapa interna de aplicação do tema, apps e configurações XFCE
├── barra.sh               # Monta a barra de tarefas própria e atalhos de captura
├── explorador.sh          # Configura o Thunar, o Explorador próprio e "Este Computador"
├── area-trabalho.sh       # Atalhos confiáveis e tamanho de fonte na Área de Trabalho
├── bin/                   # Executáveis leves (win11-*)
├── start-lib/             # Código do Menu Iniciar
├── settings-lib/          # Código do app Configurações
├── tarefas-lib/           # Código do Gerenciador de Tarefas
├── explorer-lib/          # Código do Explorador de Arquivos e "Este Computador"
├── applications/          # Atalhos .desktop locais
├── tema/Win11-Light/      # Tema GTK/XFWM (GPL-3.0, ver TERCEIROS.md)
├── winapps/               # Suporte opcional a programas do Windows (Wine)
├── melhorias/             # Office, Win+V, emojis, Num Lock e pontos de restauração (opcional)
├── otimizar/              # Otimizações opcionais de memória e navegador
├── sistema/               # Telas opcionais de inicialização (Plymouth) e login (LightDM)
├── docs/                  # Documentação complementar e imagens/GIFs
└── .github/workflows/     # Verificação automática de sintaxe (bash -n e py_compile)
```

---

## Como contribuir

Toda alteração entra por **pull request** e precisa da aprovação do dono do projeto — nada vai direto para o ramo `main`.

Veja as regras completas em [CONTRIBUTING.md](CONTRIBUTING.md).

---

## Licença e créditos

- **Código próprio:** licença [MIT](LICENSE).
- **Tema em `tema/Win11-Light/`:** licença **GPL-3.0**, modificado a partir de [`yeyushengfan258/Win11-gtk-theme`](https://github.com/yeyushengfan258/Win11-gtk-theme). **Não** é MIT.
- **Atalhos em `applications/` que vieram de outros projetos:** seguem a licença de cada um, listada em [TERCEIROS.md](TERCEIROS.md). **Não** são MIT.
- **Fontes de símbolos do Wine:** geradas localmente no computador de quem instala, a partir de fontes livres do sistema (nada da Microsoft).
- Detalhes completos em [TERCEIROS.md](TERCEIROS.md).

---

> **Aviso legal:** este é um projeto independente, **sem nenhum vínculo com a Microsoft**. "Windows" é marca da Microsoft, citada apenas para descrever a semelhança visual e de uso. **Nenhum arquivo da Microsoft** (fontes, ícones, sons, papéis de parede ou executáveis) está incluído neste repositório.
