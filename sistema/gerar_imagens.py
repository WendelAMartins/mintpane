#!/usr/bin/env python3
"""Gera as imagens PNG pequenas do tema Plymouth 'win11' usando pycairo.

Este script nao precisa de root nem de internet, e gera apenas 6 PNGs leves
dentro de sistema/plymouth/win11/ para manter o initramfs enxuto.
"""

from __future__ import annotations

import math
from pathlib import Path

import cairo


DEST_DIR = Path(__file__).resolve().parent / "plymouth" / "win11"


def rounded_rect(ctx: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    """Desenha um retangulo de cantos arredondados no contexto Cairo."""
    r = min(r, w / 2.0, h / 2.0)
    ctx.new_sub_path()
    ctx.arc(x + w - r, y + r, r, -math.pi / 2.0, 0.0)
    ctx.arc(x + w - r, y + h - r, r, 0.0, math.pi / 2.0)
    ctx.arc(x + r, y + h - r, r, math.pi / 2.0, math.pi)
    ctx.arc(x + r, y + r, r, math.pi, 3.0 * math.pi / 2.0)
    ctx.close_path()


def save_png(surface: cairo.ImageSurface, name: str) -> None:
    """Salva o surface em PNG e informa o tamanho gerado."""
    path = DEST_DIR / name
    surface.write_to_png(str(path))
    size = path.stat().st_size
    print(f"  gerado: {path.name} ({surface.get_width()}x{surface.get_height()}, {size} bytes)")


def gerar_logo() -> None:
    """Janela azul de 4 quadros arredondados (96x96)."""
    size = 96
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    ctx = cairo.Context(surf)
    ctx.set_operator(cairo.OPERATOR_SOURCE)
    ctx.set_source_rgba(0, 0, 0, 0)
    ctx.paint()
    ctx.set_operator(cairo.OPERATOR_OVER)

    pad = 8.0
    gap = 6.0
    tile = (size - 2.0 * pad - gap) / 2.0
    radius = 5.0

    # Azul limpo inspirado no estilo moderno (sem arquivos proprietarios).
    cores = [
        (0.00, 0.47, 0.83, 1.0),  # superior esquerdo (#0078D4)
        (0.05, 0.52, 0.88, 1.0),  # superior direito
        (0.00, 0.43, 0.78, 1.0),  # inferior esquerdo
        (0.03, 0.49, 0.85, 1.0),  # inferior direito
    ]

    posicoes = [
        (pad, pad),
        (pad + tile + gap, pad),
        (pad, pad + tile + gap),
        (pad + tile + gap, pad + tile + gap),
    ]

    for (x, y), rgba in zip(posicoes, cores):
        rounded_rect(ctx, x, y, tile, tile, radius)
        ctx.set_source_rgba(*rgba)
        ctx.fill()

    save_png(surf, "logo.png")


def gerar_dot() -> None:
    """Pontinho branco anti-aliased para o circulo girando (8x8)."""
    size = 8
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    ctx = cairo.Context(surf)
    ctx.arc(size / 2.0, size / 2.0, 2.8, 0.0, 2.0 * math.pi)
    ctx.set_source_rgba(1.0, 1.0, 1.0, 1.0)
    ctx.fill()
    save_png(surf, "dot.png")


def gerar_texto(nome: str, texto: str, width: int, height: int = 36) -> None:
    """Renderiza rotulo branco centralizado com fonte sans-serif livre."""
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    ctx = cairo.Context(surf)
    ctx.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
    ctx.set_font_size(18.0)

    ext = ctx.text_extents(texto)
    x = (width - ext.width) / 2.0 - ext.x_bearing
    y = (height - ext.height) / 2.0 - ext.y_bearing

    ctx.move_to(x, y)
    ctx.set_source_rgba(0.95, 0.95, 0.95, 1.0)
    ctx.show_text(texto)
    save_png(surf, nome)


def gerar_box() -> None:
    """Caixa discreta para campo de senha de disco (320x44)."""
    width, height = 320, 44
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    ctx = cairo.Context(surf)

    rounded_rect(ctx, 1.0, 1.0, width - 2.0, height - 2.0, 6.0)
    ctx.set_source_rgba(0.10, 0.10, 0.10, 0.95)
    ctx.fill_preserve()

    ctx.set_line_width(1.5)
    ctx.set_source_rgba(0.00, 0.47, 0.83, 0.85)
    ctx.stroke()

    save_png(surf, "box.png")


def gerar_bullet() -> None:
    """Marcador circular de caractere de senha (8x8)."""
    size = 8
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    ctx = cairo.Context(surf)
    ctx.arc(size / 2.0, size / 2.0, 2.5, 0.0, 2.0 * math.pi)
    ctx.set_source_rgba(0.96, 0.96, 0.96, 1.0)
    ctx.fill()
    save_png(surf, "bullet.png")


def main() -> None:
    DEST_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Gerando imagens em: {DEST_DIR}")
    gerar_logo()
    gerar_dot()
    gerar_texto("iniciando.png", "Iniciando", 160)
    gerar_texto("desligando.png", "Desligando", 180)
    gerar_box()
    gerar_bullet()
    print("Concluido.")


if __name__ == "__main__":
    main()
