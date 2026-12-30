# Documentação complementar

Visão técnica rápida dos módulos opcionais e das imagens usadas no `README.md` / `README.en.md`.

## Imagens e demonstrações (`docs/img/`)

- `docs/img/area-de-trabalho.webp` — área de trabalho
- `docs/img/menu.webp` — Menu Iniciar com busca
- `docs/img/explorador.webp` — Este Computador e uma pasta aberta
- `docs/img/configuracoes.webp` — aplicativo Configurações
- `docs/img/abrir-exe.webp` — aviso ao abrir um programa do Windows
- `docs/img/programas.webp` — Programas e Recursos
- `docs/img/emoji.webp` — painel de emojis
- `docs/img/energia.webp` — opções de energia

## `winapps/` — Programas do Windows (opcional)

Scripts para instalar e executar programas `.exe`, `.msi`, `.bat` e `.lnk` via Wine, mantendo a pasta pessoal protegida contra exposição total.

| Arquivo | Função |
| --- | --- |
| `winapps/preparar-programas.sh` | Executa com `sudo`. Adiciona arquitetura `i386` e instala `wine`, `wine64`, `wine32:i386`, `icoutils` e `python3-fonttools` apenas de repositórios já configurados. Aborta se o `apt` tentar remover pacotes. |
| `winapps/instalar-winapps.sh` | Executa sem `sudo`. Copia os scripts para `~/.local/share/win11-programas/app`, cria o link `~/.local/bin/win11-abrir-programa` e associa `.exe`, `.msi`, `.lnk` e `.bat` salvando as associações anteriores. |
| `winapps/win11-abrir-programa` | Script Python/GTK que identifica o tipo real do arquivo (*magic bytes*), bloqueia drivers/antivírus/16 bits/ARM, pede confirmação para instaladores e arquivos em `Downloads`, prepara o prefixo na primeira vez e abre no Wine. |
| `winapps/preparar-prefixo.sh` | Cria o prefixo Wine 64 bits em `~/.local/share/win11-programas/prefixo`, remove `Z:`, mantém ligadas apenas `Downloads`, `Documentos` e `Área de Trabalho`, ajusta DPI/tema/fontes livres e desativa associações automáticas de arquivo do Wine. |
| `winapps/gerar_fontes_simbolos.py` | Gera `Wingdings.ttf`, `Webdings.ttf` e `Symbol.ttf` localmente a partir de fontes livres em `/usr/share/fonts`, registra avisos de RFN e nunca usa fontes da Microsoft. |
| `winapps/finalizar.sh` | Espera o término do Wine sem manter Python/GTK em memória, remove a unidade temporária e chama `atalhos.py`. |
| `winapps/atalhos.py` | Limpa atalhos ruidosos (*Uninstall*, *Readme*), extrai o maior ícone (`wrestool`/`icotool`) e ajusta `.desktop` do prefixo. |
| `winapps/programas_windows.py` | Lê chaves `Uninstall` de `system.reg` e `user.reg` sem iniciar o Wine e executa desinstalações quando solicitado. |
| `winapps/FONTES-LICENCA.txt` | Texto base de licença (SIL OFL 1.1) e regras sobre fontes livres e RFN. |
| `winapps/remover-winapps.sh` | Executa sem `sudo`. Restaura associações anteriores, remove o abridor e pergunta antes de apagar `~/.local/share/win11-programas/prefixo`. |

## `otimizar/` — Otimizações para hardware modesto (opcional)

Scripts reversíveis voltados a computadores com pouca RAM e CPU fraca.

| Arquivo | Execução | O que faz | Como desfazer |
| --- | --- | --- | --- |
| `otimizar/otimizar-sistema.sh` | `sudo bash otimizar/otimizar-sistema.sh` | Ativa `zswap` com `lz4` e `zsmalloc` (`max_pool_percent=20`, `vm.page-cluster=0`) quando há swap em disco e suporte a `zswap`; grava políticas **recomendadas** para Chrome/Chromium/Brave/Edge (`HighEfficiencyModeEnabled: true`, `BackgroundModeEnabled: false`); limita o `journald` (`SystemMaxUse=200M`, `RuntimeMaxUse=32M`). | `sudo bash otimizar/otimizar-sistema.sh --desfazer` |
| `otimizar/otimizar-usuario.sh` | `bash otimizar/otimizar-usuario.sh` | Sem `sudo`. Desativa vídeo AV1 no Firefox (`media.av1.enabled = false`) via bloco marcado em `user.js` quando o processador não tem decodificação AV1 por hardware. | `bash otimizar/otimizar-usuario.sh --desfazer` *(com Firefox fechado)* |
| `otimizar/win11-bandeja` | *(chamado pelo login e pelo timer)* | Script Python (só stdlib, nunca residente). `--login` inicia `blueman-applet` e `system-config-printer-applet` só se houver dispositivo/impressora (ou se a consulta falhar). `--atualizacoes` roda `mintupdate-cli list` em baixa prioridade e avisa por `notify-send` quando a lista muda ou após 2 dias. | Removido por `otimizar-bandeja.sh --desfazer` |
| `otimizar/otimizar-bandeja.sh` | `bash otimizar/otimizar-bandeja.sh` | Sem `sudo`. Copia `win11-bandeja` para `~/.local/bin`, oculta o autostart de `mintupdate`, `blueman` e `print-applet` (guardando cópia original e respeitando `Hidden=true` já existente), cria `win11-bandeja.desktop` e ativa o timer de usuário a cada 12 h. | `bash otimizar/otimizar-bandeja.sh --desfazer` |
| `otimizar/otimizar-inicio.sh` | `sudo bash otimizar/otimizar-inicio.sh` | Desliga `ModemManager` (sem modem), `cups-browsed` (sem impressora) e `NetworkManager-wait-online`, registrando só o que estava habilitado e foi desligado. Reduz `GRUB_TIMEOUT` e `GRUB_RECORDFAIL_TIMEOUT` para 3 s em `grub.d`, salvando `grub.cfg` antes e revertendo se falhar ou perder entradas `menuentry`. | `sudo bash otimizar/otimizar-inicio.sh --desfazer` |

## Outros módulos opcionais

- `sistema/` — `sudo bash sistema/instalar-sistema.sh` e `sudo bash sistema/desfazer-sistema.sh` (Plymouth e Slick Greeter, sem mexer no GRUB).
