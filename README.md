[English](README.en.md) | **Português (Brasil)**

# Mint com jeito de Windows

Deixa o **Linux Mint 22 com XFCE** com a aparência e o uso parecidos com o Windows, sem deixar computadores simples lentos.

![Linux Mint 22](https://img.shields.io/badge/Linux_Mint-22-87CF3E?style=flat-square&logo=linuxmint&logoColor=white)
![XFCE 4.18](https://img.shields.io/badge/XFCE-4.18-2284F2?style=flat-square&logo=xfce&logoColor=white)
![Python 3 + GTK 3](https://img.shields.io/badge/Python_3_+_GTK_3-3776AB?style=flat-square&logo=python&logoColor=white)
![Wine 9](https://img.shields.io/badge/Wine-9-722F37?style=flat-square)
![Licença MIT](https://img.shields.io/badge/licença-MIT-blue?style=flat-square)
![PRs bem-vindos](https://img.shields.io/badge/PRs-bem--vindos-brightgreen?style=flat-square)

![Área de trabalho do Mint com jeito de Windows](docs/img/area-de-trabalho.png)

> **Estado:** experimental. Testado no dia a dia em um único notebook (Celeron N3350, 3,6 GB de RAM utilizável). Experimente primeiro em uma máquina virtual ou em um usuário de teste.

---

## Por que existe

Em casa havia um notebook simples — **Intel Celeron N3350 com 3,6 GB de RAM** — usado por gente da família acostumada ao Windows. A ideia foi continuar usando o mesmo computador, sem precisar trocar de máquina, mas com uma experiência familiar: Menu Iniciar, barra de tarefas na parte de baixo, Explorador de Arquivos claro e abertura de programas `.exe` com dois cliques.

O resultado é um conjunto de scripts leves que ajustam o XFCE dentro da pasta pessoal do usuário (`~`), sempre com cópia de segurança para voltar atrás.

---

## O que muda

### Menu Iniciar

![Menu Iniciar](docs/img/menu.gif)

O botão Iniciar e as teclas `Super` (tecla Windows) e `Super+S` abrem um menu com busca rápida e acesso aos aplicativos. O atalho `Ctrl+Alt+Delete` abre o menu de energia. Se preferir manter o menu original do XFCE, use `--sem-menu` na instalação.

### Explorador de Arquivos

![Explorador de Arquivos](docs/img/explorador.gif)

A tela **Este Computador** (também aberta por `Super+E`) mostra as pastas principais e o espaço livre dos discos. O Thunar continua instalado como reserva e pode ser aberto normalmente pelo comando `thunar`.

### Instalar programas do Windows

![Instalar programa do Windows](docs/img/instalar.gif)

Com dois cliques em um arquivo `.exe` ou `.msi`, o abridor verifica o tipo real do arquivo, mostra um aviso de segurança parecido com o do Windows para arquivos baixados e abre o programa usando o Wine em um ambiente separado — sem precisar digitar comandos no terminal.

### Resumo dos recursos

| Recurso | O que entrega |
| --- | --- |
| Painel e barra de tarefas | Barra na parte de baixo com botão Iniciar, busca, Explorador, navegador padrão, Configurações, janelas abertas, bandeja, som, energia e relógio |
| Menu Iniciar e energia | Menu próprio (`win11-start`) com busca; menu de energia em `Ctrl+Alt+Delete` |
| Explorador e "Este Computador" | Visual em detalhes, datas `dd/mm/aaaa hh:mm`, espaço livre nos discos e ações no botão direito |
| Captura de tela | `Print` / `Super+Shift+S` (região), `Alt+Print` (janela), `Super+Print` / `Shift+Print` (tela inteira) |
| Tema e terminal | Tema claro `Win11-Light` no GTK 3 e nas janelas, touchpad com toque para clicar, terminal ajustado |
| Programas do Windows (opcional) | Suporte a `.exe`, `.msi`, `.bat` e `.lnk` via Wine, além de `.deb`, `.AppImage` e `.flatpakref` |
| Otimizações (opcional) | Memória compactada (`zswap` com `lz4`), política recomendada no Chrome/Chromium e ajuste de vídeo AV1 no Firefox |
| Telas do sistema (opcional) | Tema de inicialização (Plymouth) e login/bloqueio (Slick Greeter) com backup e reversão |
| Laser (opcional) | Chat de IA dentro do Rayforge para projetos de corte a laser |

---

## Programas do Windows

O suporte a programas do Windows é opcional e fica em `winapps/`.

### Como funciona

- O instalador `winapps/preparar-programas.sh` (executado com `sudo`) instala o Wine (`wine`, `wine64`, `wine32:i386`), `icoutils` (para extrair ícones), `python3-fonttools` (para gerar fontes de símbolos livres), `git` e `gh`.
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
| Gerenciador de janelas (`xfwm4`) | **76 MB** | Memória real (PSS) |
| Painel completo (`xfce4-panel` + itens) | **cerca de 70 MB** | Memória real (PSS) |
| Área de trabalho (`xfdesktop`) | **24 MB** | Memória real (PSS) |
| Memória compactada (`zswap` com `lz4`) | **4,2×** em **14 microssegundos** por página de 4 KB | Amostra de **182 páginas** |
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

git clone https://github.com/WendelAMartins/mint-jeito-windows.git
cd mint-jeito-windows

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
| `--com-laser` | Executa também `laser/instalar-laser.sh` (chat de IA do Rayforge) |
| `--sem-menu` | Mantém o menu atual do painel e os atalhos `Super_L` / `<Super>s` |
| `-h`, `--help` | Mostra a ajuda |

### Programas do Windows (opcional)

O Wine precisa de permissão de administrador (executado separado, com `sudo`):

```bash
# Instala Wine, icoutils, python3-fonttools, git e gh (só repositórios já configurados)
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
# Comprime páginas inativas na memória (zswap + lz4 + zsmalloc) e aplica
# políticas recomendadas no Chrome/Chromium (economia de memória e sem rodar em segundo plano)
sudo bash otimizar/otimizar-sistema.sh

# Sem sudo: desativa vídeo AV1 no Firefox quando o processador não decodifica AV1 por hardware
bash otimizar/otimizar-usuario.sh
```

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
# Desfaz zswap, vm.page-cluster e políticas do Chrome/Chromium
sudo bash otimizar/otimizar-sistema.sh --desfazer

# Desfaz o ajuste de AV1 no Firefox (feche o Firefox antes)
bash otimizar/otimizar-usuario.sh --desfazer
```

### Telas do sistema e módulo laser

```bash
# Se instalou as telas de login/inicialização
sudo bash sistema/desfazer-sistema.sh

# Se instalou o chat de IA do Rayforge
bash laser/remover-laser.sh
```

---

## Segurança e privacidade

- **Sem `sudo` escondido:** `./instalar.sh`, `./restaurar.sh`, `winapps/instalar-winapps.sh`, `winapps/remover-winapps.sh`, `melhorias/instalar-melhorias.sh`, `otimizar/otimizar-usuario.sh` e `laser/instalar-laser.sh` rodam apenas dentro da sua pasta pessoal e recusam execução como root quando aplicável.
- **Passos com administrador separados:** `winapps/preparar-programas.sh`, `melhorias/preparar-melhorias.sh`, `otimizar/otimizar-sistema.sh` e `sistema/instalar-sistema.sh` ficam isolados e claros.
- **Trava de segurança no `apt`:** `winapps/preparar-programas.sh` usa apenas repositórios já configurados no sistema e interrompe se a instalação fosse remover algum pacote existente.
- **O Wine não é uma barreira de segurança:** embora a unidade `Z:` seja removida, um programa malicioso do Windows ainda pode ler ou alterar arquivos em `Downloads`, `Documentos` e `Área de Trabalho`. Só execute programas em que você confia.
- **Verificação antes de abrir:** `win11-abrir-programa` identifica o tipo real do arquivo pelo conteúdo (*magic bytes*), exibe aviso de segurança para instaladores e arquivos em `Downloads` e não usa `shell=True`.
- **Sem telemetria:** os scripts principais não enviam dados pela internet.
- **Falhas de segurança:** não abra *issue* pública; use **Security > Report a vulnerability** no GitHub.

---

## Laser (opcional)

O módulo `laser/` instala um chat de IA dentro do [Rayforge](https://rayforge.org/) (`org.rayforge.rayforge`) para auxiliar na edição de projetos de corte a laser:

```bash
# Pelo instalador principal:
./instalar.sh --com-laser

# Ou diretamente (sem sudo):
bash laser/instalar-laser.sh
```

O Rayforge continua isolado em Flatpak e ganha permissão apenas para conversar com a ponte D-Bus `br.win11.LaserIA`. Para remover apenas o chat (mantendo o Rayforge, seus projetos e configurações da máquina):

```bash
bash laser/remover-laser.sh
```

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
├── explorer-lib/          # Código do Explorador de Arquivos e "Este Computador"
├── applications/          # Atalhos .desktop locais
├── tema/Win11-Light/      # Tema GTK/XFWM (GPL-3.0, ver TERCEIROS.md)
├── winapps/               # Suporte opcional a programas do Windows (Wine)
├── melhorias/             # Office, Win+V, emojis, Num Lock e pontos de restauração (opcional)
├── otimizar/              # Otimizações opcionais de memória e navegador
├── sistema/               # Telas opcionais de inicialização (Plymouth) e login (LightDM)
├── laser/                 # Chat de IA opcional para o Rayforge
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
