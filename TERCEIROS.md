# Trabalho de terceiros

| Pasta / Recurso | Origem | Licença |
| --- | --- | --- |
| `tema/Win11-Light/` | Modificado a partir da família de temas [Win11-gtk-theme](https://github.com/yeyushengfan258/Win11-gtk-theme), de `yeyushengfan258` | GPL-3.0 (`tema/Win11-Light/COPYING`) — **não** é MIT |

## Fontes usadas em `winapps/` (geradas localmente)

Nenhuma fonte proprietária é incluída ou redistribuída neste repositório.

- Durante o preparo do prefixo Wine (`winapps/preparar-prefixo.sh`), o script `winapps/gerar_fontes_simbolos.py` gera `Wingdings.ttf`, `Webdings.ttf` e `Symbol.ttf` **localmente no computador de quem instala**, usando `python3-fonttools` exclusivamente a partir de **fontes livres** já presentes em `/usr/share/fonts` (por exemplo: Noto Sans Symbols, Noto Sans Symbols 2, Symbola, DejaVu Sans, FreeSans ou Liberation Sans).
- O script verifica avisos de *Reserved Font Name* (RFN) nas fontes de origem e grava o resultado junto às fontes geradas em `~/.local/share/win11-programas/fontes/` (`FONTES-LICENCA.txt` e `FONTES-RELATORIO.txt`). Veja o texto base da SIL Open Font License 1.1 em `winapps/FONTES-LICENCA.txt`.
- Para texto em programas Windows, o prefixo substitui nomes comuns por fontes livres com métricas compatíveis (`Liberation Sans`, `Liberation Serif`, `Liberation Mono` ou `DejaVu` como reserva).
- **Nada da Microsoft** (fontes, ícones, sons, papéis de parede ou executáveis) é copiado, lido ou distribuído.

## Não incluídos, mas usados se estiverem instalados

- [Win11-icon-theme](https://github.com/yeyushengfan258/Win11-icon-theme), de `yeyushengfan258` (GPL-3.0), baseado no Yaru.
- [Wine](https://www.winehq.org/), `icoutils` e `python3-fonttools`, instalados diretamente dos repositórios já configurados no sistema por `winapps/preparar-programas.sh`.
- [Rayforge](https://rayforge.org/), usado apenas pelo módulo opcional `laser/`.

## Aviso

Este projeto é independente e **não tem vínculo com a Microsoft**. "Windows" é marca da Microsoft, citada apenas para descrever a semelhança. Nenhum arquivo da Microsoft é distribuído aqui.

## Atalhos em `applications/`

Cópias modificadas (nome, ícone e comando) dos atalhos `.desktop` dos projetos abaixo. Continuam sob a licença de cada projeto, **não** sob MIT:

| Arquivo | Projeto de origem | Licença |
| --- | --- | --- |
| `libreoffice-writer.desktop`, `libreoffice-calc.desktop` | [LibreOffice](https://www.libreoffice.org/) | MPL-2.0 (com partes Apache-2.0) |
| `thunar.desktop`, `xfce4-*.desktop`, `xfce-settings-manager.desktop` | [Xfce](https://gitlab.xfce.org/) | GPL-2.0 ou posterior |
| `mintinstall.desktop`, `pix.desktop`, `org.x.editor.desktop` | [Linux Mint](https://github.com/linuxmint) | licença GPL do respectivo projeto |
| `org.gnome.Calculator.desktop` | [GNOME Calculator](https://gitlab.gnome.org/GNOME/gnome-calculator) | GPL-3.0 ou posterior |
| `com.github.maoschanz.drawing.desktop` | [Drawing](https://github.com/maoschanz/drawing) | GPL-3.0 ou posterior |
| `io.github.celluloid_player.Celluloid.desktop` | [Celluloid](https://github.com/celluloid-player/celluloid) | GPL-3.0 ou posterior |

Os arquivos `win11-*.desktop` são deste projeto (MIT). O papel de parede `sistema/wallpaper.jpg` foi desenhado por código para este projeto (MIT).
