#!/usr/bin/env python3
"""
Gera fontes livres de simbolos (`Wingdings.ttf`, `Webdings.ttf` e `Symbol.ttf`)
usando fontTools a partir de fontes livres instaladas em /usr/share/fonts
(ex.: Noto Sans Symbols, Noto Sans Symbols 2, DejaVu Sans, Symbola).

Caracteristicas atendidas:
- cmap de simbolo (platformID=3, platEncID=0) em 0xF020..0xF0FF
- cmap Mac Roman (platformID=1, platEncID=0) em 0x20..0xFF
- OS/2 com ulCodePageRange1 bit 31 (Symbol Character Set = 0x80000000)
- OS/2 usWinAscent / usWinDescent calculados a partir dos glifos reais
- Tabela Wingdings completa de 0x20 a 0xFF (mapeada para Unicode)
- Nunca substitui um glifo ausente por outro errado em silencio: lista todos
  os code points sem glifo disponivel nas fontes livres.
- Verifica se as fontes de origem tem "Reserved Font Name" (RFN) e documenta
  em FONTES-LICENCA.txt e FONTES-RELATORIO.txt.
- NUNCA usa nem copia fontes da Microsoft.
"""
import argparse
import os
import sys
from pathlib import Path

try:
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.recordingPen import DecomposingRecordingPen
    from fontTools.pens.cu2quPen import Cu2QuPen
    from fontTools.pens.t2CharStringPen import T2CharStringPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.ttLib import TTFont, newTable
    from fontTools.ttLib.tables._c_m_a_p import CmapSubtable
except ImportError as exc:
    sys.stderr.write(
        "Erro: fontTools nao esta instalado. Instale python3-fonttools.\n"
        f"Detalhe: {exc}\n"
    )
    sys.exit(1)

UPM = 1000
FONT_DIRS = [
    "/usr/share/fonts/truetype/noto",
    "/usr/share/fonts/opentype/noto",
    "/usr/share/fonts/truetype/dejavu",
    "/usr/share/fonts/truetype/liberation",
    "/usr/share/fonts/truetype/freefont",
    "/usr/share/fonts/truetype/symbola",
    "/usr/share/fonts/truetype",
    "/usr/share/fonts/opentype",
    "/usr/share/fonts",
]

# Ordem de preferencia: fontes livres de simbolos primeiro.
PREFERRED_FILENAMES = [
    "NotoSansSymbols2-Regular.ttf",
    "NotoSansSymbols-Regular.ttf",
    "NotoSansSymbols-Regular.otf",
    "NotoSansSymbols2-Regular.otf",
    "Symbola.ttf",
    "Symbola_hint.ttf",
    "DejaVuSans.ttf",
    "DejaVuSans-Regular.ttf",
    "FreeSans.ttf",
    "LiberationSans-Regular.ttf",
    "NotoSans-Regular.ttf",
]

# Ignorar sempre qualquer arquivo que pareca fonte proprietaria.
FORBIDDEN_PATTERNS = ("wingding", "webding", "symbol.ttf", "segoe", "calibri", "arial", "times", "microsoft")

# Tabela Wingdings (0x20..0xFF) -> code point Unicode (ou None se sem equivalente padrao).
WINGDINGS_MAP = {
    0x20: 0x0020,  # space
    0x21: 0x1F589, # pencil
    0x22: 0x2702,  # black scissors
    0x23: 0x2701,  # upper blade scissors
    0x24: 0x1F453, # eyeglasses
    0x25: 0x1F56D, # ringing bell
    0x26: 0x1F56E, # book
    0x27: 0x1F56F, # candle
    0x28: 0x260E,  # black telephone
    0x29: 0x2706,  # telephone location sign
    0x2A: 0x2709,  # envelope
    0x2B: 0x1F583, # stamped envelope
    0x2C: 0x1F4EA, # closed mailbox with lowered flag
    0x2D: 0x1F4EB, # closed mailbox with raised flag
    0x2E: 0x1F4EC, # open mailbox with raised flag
    0x2F: 0x1F4ED, # open mailbox with lowered flag
    0x30: 0x1F4C1, # file folder
    0x31: 0x1F4C2, # open file folder
    0x32: 0x1F5CE, # document
    0x33: 0x1F5CF, # page
    0x34: 0x1F5D0, # pages
    0x35: 0x1F5C4, # file cabinet
    0x36: 0x231B,  # hourglass
    0x37: 0x2328,  # keyboard
    0x38: 0x1F5B1, # three button mouse
    0x39: 0x1F5B2, # trackball
    0x3A: 0x1F5A5, # desktop computer
    0x3B: 0x1F5AB, # white hard shell floppy disk
    0x3C: 0x1F5AC, # soft shell floppy disk
    0x3D: 0x1F5B4, # hard disk
    0x3E: 0x2707,  # tape drive
    0x3F: 0x270D,  # writing hand
    0x40: 0x1F58E, # left writing hand
    0x41: 0x270C,  # victory hand
    0x42: 0x1F44C, # ok hand sign
    0x43: 0x1F44D, # thumbs up sign
    0x44: 0x1F44E, # thumbs down sign
    0x45: 0x261C,  # white left pointing index
    0x46: 0x261E,  # white right pointing index
    0x47: 0x261D,  # white up pointing index
    0x48: 0x261F,  # white down pointing index
    0x49: 0x270B,  # raised hand
    0x4A: 0x263A,  # 'J' carinha feliz (white smiling face)
    0x4B: 0x1F610, # 'K' carinha neutra (neutral face)
    0x4C: 0x2639,  # 'L' carinha triste (white frowning face)
    0x4D: 0x1F4A3, # bomb
    0x4E: 0x2620,  # skull and crossbones
    0x4F: 0x2690,  # white flag
    0x50: 0x1F3F1, # white pennant
    0x51: 0x2708,  # airplane
    0x52: 0x263C,  # white sun with rays
    0x53: 0x1F4A7, # droplet
    0x54: 0x2744,  # snowflake
    0x55: 0x1F546, # white latin cross
    0x56: 0x271E,  # shadowed white latin cross
    0x57: 0x1F548, # celtic cross
    0x58: 0x2720,  # maltese cross
    0x59: 0x2721,  # star of david
    0x5A: 0x262A,  # star and crescent
    0x5B: 0x262F,  # yin yang
    0x5C: 0x1F549, # om symbol
    0x5D: 0x2638,  # wheel of dharma
    0x5E: 0x2648,  # aries
    0x5F: 0x2649,  # taurus
    0x60: 0x264A,  # gemini
    0x61: 0x264B,  # cancer
    0x62: 0x264C,  # leo
    0x63: 0x264D,  # virgo
    0x64: 0x264E,  # libra
    0x65: 0x264F,  # scorpius
    0x66: 0x2650,  # sagittarius
    0x67: 0x2651,  # capricorn
    0x68: 0x2652,  # aquarius
    0x69: 0x2653,  # pisces
    0x6A: 0x1F670, # script ligature et ornament
    0x6B: 0x1F675, # swash ampersand ornament
    0x6C: 0x25CF,  # black circle
    0x6D: 0x274D,  # shadowed white circle
    0x6E: 0x25A0,  # black square
    0x6F: 0x25A1,  # white square
    0x70: 0x25A2,  # white square with rounded corners
    0x71: 0x2751,  # lower right shadowed white square
    0x72: 0x2752,  # upper right shadowed white square
    0x73: 0x2B27,  # black medium lozenge
    0x74: 0x29EB,  # black lozenge
    0x75: 0x25C6,  # black diamond
    0x76: 0x2756,  # black diamond minus white X
    0x77: 0x2B29,  # black small diamond
    0x78: 0x2327,  # x in a rectangle box
    0x79: 0x2353,  # apl functional symbol quad up caret
    0x7A: 0x2318,  # place of interest sign
    0x7B: 0x2740,  # white florette
    0x7C: 0x273F,  # black florette
    0x7D: 0x275D,  # heavy double turned comma quotation mark ornament
    0x7E: 0x275E,  # heavy double comma quotation mark ornament
    0x7F: 0x25AF,  # white vertical rectangle
    0x80: 0x24EA,  # circled digit zero
    0x81: 0x2460,  # circled digit one
    0x82: 0x2461,  # circled digit two
    0x83: 0x2462,  # circled digit three
    0x84: 0x2463,  # circled digit four
    0x85: 0x2464,  # circled digit five
    0x86: 0x2465,  # circled digit six
    0x87: 0x2466,  # circled digit seven
    0x88: 0x2467,  # circled digit eight
    0x89: 0x2468,  # circled digit nine
    0x8A: 0x2469,  # circled number ten
    0x8B: 0x24FF,  # negative circled digit zero
    0x8C: 0x2776,  # dingbat negative circled digit one
    0x8D: 0x2777,  # dingbat negative circled digit two
    0x8E: 0x2778,  # dingbat negative circled digit three
    0x8F: 0x2779,  # dingbat negative circled digit four
    0x90: 0x277A,  # dingbat negative circled digit five
    0x91: 0x277B,  # dingbat negative circled digit six
    0x92: 0x277C,  # dingbat negative circled digit seven
    0x93: 0x277D,  # dingbat negative circled digit eight
    0x94: 0x277E,  # dingbat negative circled digit nine
    0x95: 0x277F,  # dingbat negative circled number ten
    0x96: 0x1F662, # bud
    0x97: 0x1F660, # bud
    0x98: 0x1F661, # bud
    0x99: 0x1F663, # bud
    0x9A: 0x1F65E, # bud
    0x9B: 0x1F65C, # bud
    0x9C: 0x1F65D, # bud
    0x9D: 0x1F65F, # bud
    0x9E: 0x00B7,  # middle dot
    0x9F: 0x2022,  # bullet
    0xA0: 0x25AA,  # black small square
    0xA1: 0x25CB,  # white circle
    0xA2: 0x2B55,  # heavy large circle
    0xA3: None,    # sem equivalente Unicode exato
    0xA4: 0x25C9,  # fisheye
    0xA5: 0x25CE,  # bullseye
    0xA6: None,    # circleshadowup (sem equivalente Unicode exato)
    0xA7: 0x25AA,  # black small square
    0xA8: 0x25FB,  # white medium square
    0xA9: None,    # tristar2 (sem equivalente Unicode amplo)
    0xAA: 0x2726,  # black four pointed star
    0xAB: 0x2605,  # black star
    0xAC: 0x2736,  # six pointed black star
    0xAD: 0x2734,  # eight pointed black star
    0xAE: 0x2739,  # twelve pointed black star
    0xAF: 0x2735,  # eight pointed pinwheel star
    0xB0: 0x2316,  # position indicator
    0xB1: 0x2316,  # target
    0xB2: 0x2727,  # white four pointed star
    0xB3: 0x2311,  # square lozenge
    0xB4: 0x2756,  # diamond ornament
    0xB5: 0x272A,  # circled white star
    0xB6: 0x2730,  # shadowed white star
    0xB7: 0x1F550, # clock face one oclock
    0xB8: 0x1F551, # clock face two oclock
    0xB9: 0x1F552, # clock face three oclock
    0xBA: 0x1F553, # clock face four oclock
    0xBB: 0x1F554, # clock face five oclock
    0xBC: 0x1F555, # clock face six oclock
    0xBD: 0x1F556, # clock face seven oclock
    0xBE: 0x1F557, # clock face eight oclock
    0xBF: 0x1F558, # clock face nine oclock
    0xC0: 0x1F559, # clock face ten oclock
    0xC1: 0x1F55A, # clock face eleven oclock
    0xC2: 0x1F55B, # clock face twelve oclock
    # 0xC3..0xD4: setas em fita e folhas ornamentais
    0xC3: 0x2BB0,
    0xC4: 0x2BB1,
    0xC5: 0x2BB2,
    0xC6: 0x2BB3,
    0xC7: 0x2BB4,
    0xC8: 0x2BB5,
    0xC9: 0x2BB6,
    0xCA: 0x2BB7,
    0xCB: 0x1F66A,
    0xCC: 0x1F66B,
    0xCD: 0x1F655,
    0xCE: 0x1F654,
    0xCF: 0x1F657,
    0xD0: 0x1F656,
    0xD1: 0x1F650,
    0xD2: 0x1F651,
    0xD3: 0x1F652,
    0xD4: 0x1F653,
    0xD5: 0x232B,  # erase to the left
    0xD6: 0x2326,  # erase to the right
    0xD7: 0x2B98,  # three-d top-lighted leftwards equilateral arrowhead
    0xD8: 0x2B9A,  # three-d top-lighted rightwards equilateral arrowhead
    0xD9: 0x2B99,  # three-d right-lighted upwards equilateral arrowhead
    0xDA: 0x2B9B,  # three-d left-lighted downwards equilateral arrowhead
    0xDB: 0x2B88,  # leftwards black circled white arrow
    0xDC: 0x2B8A,  # rightwards black circled white arrow
    0xDD: 0x2B89,  # upwards black circled white arrow
    0xDE: 0x2B8B,  # downwards black circled white arrow
    0xDF: 0x1F868, # wide-headed leftwards barb arrow
    0xE0: 0x1F86A, # wide-headed rightwards barb arrow
    0xE1: 0x1F869, # wide-headed upwards barb arrow
    0xE2: 0x1F86B, # wide-headed downwards barb arrow
    0xE3: 0x1F86C, # wide-headed north west barb arrow
    0xE4: 0x1F86D, # wide-headed north east barb arrow
    0xE5: 0x1F86F, # wide-headed south west barb arrow
    0xE6: 0x1F86E, # wide-headed south east barb arrow
    0xE7: 0x1F878, # heavy wide-headed leftwards barb arrow
    0xE8: 0x1F87A, # heavy wide-headed rightwards barb arrow
    0xE9: 0x1F879, # heavy wide-headed upwards barb arrow
    0xEA: 0x1F87B, # heavy wide-headed downwards barb arrow
    0xEB: 0x1F87C, # heavy wide-headed north west barb arrow
    0xEC: 0x1F87D, # heavy wide-headed north east barb arrow
    0xED: 0x1F87F, # heavy wide-headed south west barb arrow
    0xEE: 0x1F87E, # heavy wide-headed south east barb arrow
    0xEF: 0x21E6,  # leftwards white arrow
    0xF0: 0x21E8,  # rightwards white arrow
    0xF1: 0x21E7,  # upwards white arrow
    0xF2: 0x21E9,  # downwards white arrow
    0xF3: 0x2B04,  # left right white arrow
    0xF4: 0x21F3,  # up down white arrow
    0xF5: 0x2B00,  # north east white arrow
    0xF6: 0x2B01,  # north west white arrow
    0xF7: 0x2B03,  # south west white arrow
    0xF8: 0x2B02,  # south east white arrow
    0xF9: 0x1F8AC, # leftwards arrow head
    0xFA: 0x1F8AD, # rightwards arrow head
    0xFB: 0x2717,  # ballot x
    0xFC: 0x2713,  # check mark
    0xFD: 0x2612,  # ballot box with x
    0xFE: 0x2611,  # ballot box with check
    0xFF: None,    # Windows logo (sem equivalente livre)
}

# Subconjunto util e fiel de Webdings (o que tem equivalente Unicode claro).
WEBDINGS_MAP = {
    0x20: 0x0020,
    0x21: 0x1F577,
    0x22: 0x1F578,
    0x23: 0x1F572,
    0x24: 0x1F576,
    0x25: 0x1F3C6,
    0x26: 0x1F396,
    0x27: 0x1F587,
    0x28: 0x1F5E8,
    0x29: 0x1F5E9,
    0x2A: 0x1F5F0,
    0x2B: 0x1F5F1,
    0x2C: 0x1F336,
    0x2D: 0x1F397,
    0x2E: 0x1F67E,
    0x2F: 0x1F67C,
    0x30: 0x1F5D5,
    0x31: 0x1F5D6,
    0x32: 0x1F5D7,
    0x33: 0x23F4,
    0x34: 0x23F5,
    0x35: 0x23F6,
    0x36: 0x23F7,
    0x37: 0x23EA,
    0x38: 0x23E9,
    0x39: 0x23EE,
    0x3A: 0x23ED,
    0x3B: 0x23F8,
    0x3C: 0x23F9,
    0x3D: 0x23FA,
    0x3E: 0x1F5DA,
    0x3F: 0x1F5F3,
    0x40: 0x1F6E0,
    0x41: 0x1F3D7,
    0x42: 0x1F3D8,
    0x43: 0x1F3D9,
    0x44: 0x1F3DA,
    0x45: 0x1F3DC,
    0x46: 0x1F3ED,
    0x47: 0x1F3DB,
    0x48: 0x1F3E0,
    0x49: 0x1F3D6,
    0x4A: 0x1F3DD,
    0x4B: 0x1F6E3,
    0x4C: 0x1F50D,
    0x4D: 0x1F3D4,
    0x4E: 0x1F441,
    0x4F: 0x1F442,
    0x50: 0x1F3DE,
    0x51: 0x1F3D5,
    0x52: 0x1F6E4,
    0x53: 0x1F3DF,
    0x54: 0x1F6F3,
    0x55: 0x1F56C,
    0x56: 0x1F56B,
    0x57: 0x1F568,
    0x58: 0x1F508,
    0x59: 0x1F394,
    0x5A: 0x1F395,
    0x5B: 0x1F5EC,
    0x5C: 0x1F67D,
    0x5D: 0x1F5ED,
    0x5E: 0x1F5EA,
    0x5F: 0x1F5EB,
    0x60: 0x2B94,
    0x61: 0x2714,
    0x62: 0x1F6B2,
    0x63: 0x25A1,
    0x64: 0x1F6E1,
    0x65: 0x1F4E6,
    0x66: 0x1F6F1,
    0x67: 0x25A0,
    0x68: 0x1F691,
    0x69: 0x1F6C8,
    0x6A: 0x1F6E9,
    0x6B: 0x1F6F0,
    0x6C: 0x1F7C8,
    0x6D: 0x1F574,
    0x6E: 0x26AB,
    0x6F: 0x1F6E5,
    0x70: 0x1F694,
    0x71: 0x1F5D8,
    0x72: 0x1F5D9,
    0x73: 0x2753,
    0x74: 0x1F6F2,
    0x75: 0x1F687,
    0x76: 0x1F68D,
    0x77: 0x26F3,
    0x78: 0x1F6C7,
    0x79: 0x2296,
    0x7A: 0x1F6AD,
    0x7B: 0x1F5EE,
    0x7C: 0x007C,
    0x7D: 0x1F5EF,
    0x7E: 0x1F5F2,
}

# Tabela Symbol (Adobe Symbol Encoding -> Unicode, faixa principal 0x20..0xFE).
SYMBOL_MAP = {
    0x20: 0x0020, 0x21: 0x0021, 0x22: 0x2200, 0x23: 0x0023, 0x24: 0x2203,
    0x25: 0x0025, 0x26: 0x0026, 0x27: 0x220B, 0x28: 0x0028, 0x29: 0x0029,
    0x2A: 0x2217, 0x2B: 0x002B, 0x2C: 0x002C, 0x2D: 0x2212, 0x2E: 0x002E,
    0x2F: 0x002F, 0x30: 0x0030, 0x31: 0x0031, 0x32: 0x0032, 0x33: 0x0033,
    0x34: 0x0034, 0x35: 0x0035, 0x36: 0x0036, 0x37: 0x0037, 0x38: 0x0038,
    0x39: 0x0039, 0x3A: 0x003A, 0x3B: 0x003B, 0x3C: 0x003C, 0x3D: 0x003D,
    0x3E: 0x003E, 0x3F: 0x003F, 0x40: 0x2245, 0x41: 0x0391, 0x42: 0x0392,
    0x43: 0x03A7, 0x44: 0x0394, 0x45: 0x0395, 0x46: 0x03A6, 0x47: 0x0393,
    0x48: 0x0397, 0x49: 0x0399, 0x4A: 0x03D1, 0x4B: 0x039A, 0x4C: 0x039B,
    0x4D: 0x039C, 0x4E: 0x039D, 0x4F: 0x039F, 0x50: 0x03A0, 0x51: 0x0398,
    0x52: 0x03A1, 0x53: 0x03A3, 0x54: 0x03A4, 0x55: 0x03A5, 0x56: 0x03C2,
    0x57: 0x03A9, 0x58: 0x039E, 0x59: 0x03A8, 0x5A: 0x0396, 0x5B: 0x005B,
    0x5C: 0x2234, 0x5D: 0x005D, 0x5E: 0x22A5, 0x5F: 0x005F, 0x60: 0x203E,
    0x61: 0x03B1, 0x62: 0x03B2, 0x63: 0x03C7, 0x64: 0x03B4, 0x65: 0x03B5,
    0x66: 0x03C6, 0x67: 0x03B3, 0x68: 0x03B7, 0x69: 0x03B9, 0x6A: 0x03D5,
    0x6B: 0x03BA, 0x6C: 0x03BB, 0x6D: 0x03BC, 0x6E: 0x03BD, 0x6F: 0x03BF,
    0x70: 0x03C0, 0x71: 0x03B8, 0x72: 0x03C1, 0x73: 0x03C3, 0x74: 0x03C4,
    0x75: 0x03C5, 0x76: 0x03D6, 0x77: 0x03C9, 0x78: 0x03BE, 0x79: 0x03C8,
    0x7A: 0x03B6, 0x7B: 0x007B, 0x7C: 0x007C, 0x7D: 0x007D, 0x7E: 0x223C,
    0xA0: 0x20AC, 0xA1: 0x03D2, 0xA2: 0x2032, 0xA3: 0x2264, 0xA4: 0x2044,
    0xA5: 0x221E, 0xA6: 0x0192, 0xA7: 0x2663, 0xA8: 0x2666, 0xA9: 0x2665,
    0xAA: 0x2660, 0xAB: 0x2194, 0xAC: 0x2190, 0xAD: 0x2191, 0xAE: 0x2192,
    0xAF: 0x2193, 0xB0: 0x00B0, 0xB1: 0x00B1, 0xB2: 0x2033, 0xB3: 0x2265,
    0xB4: 0x00D7, 0xB5: 0x221D, 0xB6: 0x2202, 0xB7: 0x2022, 0xB8: 0x00F7,
    0xB9: 0x2260, 0xBA: 0x2261, 0xBB: 0x2248, 0xBC: 0x2026, 0xC0: 0x2135,
    0xC1: 0x2111, 0xC2: 0x211C, 0xC3: 0x2118, 0xC4: 0x2297, 0xC5: 0x2295,
    0xC6: 0x2205, 0xC7: 0x2229, 0xC8: 0x222A, 0xC9: 0x2283, 0xCA: 0x2287,
    0xCB: 0x2284, 0xCC: 0x2282, 0xCD: 0x2286, 0xCE: 0x2208, 0xCF: 0x2209,
    0xD0: 0x2220, 0xD1: 0x2207, 0xD2: 0x00AE, 0xD3: 0x00A9, 0xD4: 0x2122,
    0xD5: 0x220F, 0xD6: 0x221A, 0xD7: 0x22C5, 0xD8: 0x00AC, 0xD9: 0x2227,
    0xDA: 0x2228, 0xDB: 0x21D4, 0xDC: 0x21D0, 0xDD: 0x21D1, 0xDE: 0x21D2,
    0xE6: 0x239B, 0xE7: 0x239C, 0xE8: 0x239D, 0xE9: 0x23A1, 0xEA: 0x23A2,
    0xEB: 0x23A3, 0xEC: 0x23A7, 0xED: 0x23A8, 0xEE: 0x23A9, 0xEF: 0x23AA,
    0xF3: 0x2320, 0xF4: 0x23AE, 0xF5: 0x2321, 0xF6: 0x239E, 0xF7: 0x239F,
    0xF8: 0x23A0, 0xF9: 0x23A4, 0xFA: 0x23A5, 0xFB: 0x23A6, 0xFC: 0x23AB,
    0xFD: 0x23AC, 0xFE: 0x23AD, 0xBD: 0x23D0, 0xBE: 0x23AF, 0xBF: 0x21B5,
    0xDF: 0x21D3, 0xE0: 0x25CA, 0xE1: 0x2329, 0xE2: 0x00AE, 0xE3: 0x00A9,
    0xE4: 0x2122, 0xE5: 0x2211, 0xF1: 0x232A, 0xF2: 0x222B,
}


def find_source_fonts():
    """Localiza fontes livres em /usr/share/fonts, em ordem de preferencia."""
    found_by_name = {}
    for root_dir in FONT_DIRS:
        if not os.path.isdir(root_dir):
            continue
        for dirpath, _dirnames, filenames in os.walk(root_dir):
            low_dir = dirpath.lower()
            if "msttcorefonts" in low_dir or "microsoft" in low_dir:
                continue
            for fn in filenames:
                low = fn.lower()
                if not low.endswith((".ttf", ".otf")):
                    continue
                if any(pat in low for pat in FORBIDDEN_PATTERNS):
                    continue
                if fn not in found_by_name:
                    found_by_name[fn] = os.path.join(dirpath, fn)

    ordered = []
    seen_paths = set()
    for pref in PREFERRED_FILENAMES:
        p = found_by_name.get(pref)
        if p and p not in seen_paths:
            ordered.append(p)
            seen_paths.add(p)

    # Fallback: outras fontes Noto/DejaVu/Symbola encontradas
    for fn, p in sorted(found_by_name.items()):
        low = fn.lower()
        if p in seen_paths:
            continue
        if any(k in low for k in ("symbol", "notosans", "dejavusans", "freesans")):
            if "bold" in low or "italic" in low or "condensed" in low or "oblique" in low:
                continue
            ordered.append(p)
            seen_paths.add(p)

    return ordered


def inspect_rfn(ttfont, font_path):
    """Inspeciona a tabela name em busca de licenca e Reserved Font Name (RFN)."""
    name_tbl = ttfont.get("name")
    info = {"path": font_path, "license": "", "rfn": False, "rfn_text": ""}
    if not name_tbl:
        return info
    parts = []
    for rec in name_tbl.names:
        if rec.nameID in (0, 13, 14):
            try:
                txt = rec.toUnicode()
            except Exception:
                continue
            parts.append(txt)
            if "reserved font name" in txt.lower():
                info["rfn"] = True
                info["rfn_text"] = txt.strip()[:300]
    info["license"] = " | ".join(dict.fromkeys(p.strip()[:200] for p in parts if p.strip()))
    return info


def copy_glyph_scaled(src_font, src_glyph_name, scale):
    """Desenha um glifo da fonte de origem em um TTGlyphPen escalado para UPM=1000.
    Decompoe glifos compostos (TTF) e converte curvas cubicas para quadraticas (OTF/CFF).
    """
    gset = src_font.getGlyphSet()
    src_glyph = gset[src_glyph_name]
    pen = TTGlyphPen(None)
    target_pen = TransformPen(pen, (scale, 0, 0, scale, 0, 0))
    if "CFF " in src_font or "CFF2" in src_font:
        target_pen = Cu2QuPen(target_pen, max_err=1.0, reverse_direction=False)
    # Grava ja decomposto (sem componentes) e repete na caneta de destino
    rec = DecomposingRecordingPen(gset)
    src_glyph.draw(rec)
    rec.replay(target_pen)
    glyph = pen.glyph()
    width = int(round(src_glyph.width * scale))
    return glyph, max(0, width)


def build_symbol_font(family_name, ps_name, code_map, sources, out_path):
    """Constroi uma fonte TrueType de simbolos com cmap (3,0) e (1,0) + OS/2 bit 31."""
    glyph_order = [".notdef", "space"]
    glyf_dict = {}
    metrics = {}

    # Glifo .notdef vazio/simples (retangulo)
    p = TTGlyphPen(None)
    p.moveTo((100, 0))
    p.lineTo((500, 0))
    p.lineTo((500, 700))
    p.lineTo((100, 700))
    p.closePath()
    p.moveTo((150, 50))
    p.lineTo((150, 650))
    p.lineTo((450, 650))
    p.lineTo((450, 50))
    p.closePath()
    glyf_dict[".notdef"] = p.glyph()
    metrics[".notdef"] = (600, 100)

    # Espaco
    glyf_dict["space"] = TTGlyphPen(None).glyph()
    metrics["space"] = (500, 0)

    cmap_3_0 = {0xF020: "space"}
    cmap_1_0 = {0x20: "space"}
    missing = []
    erros = []
    used_sources = set()

    max_y = 850
    min_y = -200

    for byte_val in range(0x20, 0x100):
        if byte_val == 0x20:
            continue
        uni = code_map.get(byte_val)
        if uni is None:
            missing.append((byte_val, None, "sem mapeamento na tabela"))
            continue

        found = False
        for src in sources:
            src_cmap = src["cmap"]
            gname = src_cmap.get(uni)
            if not gname:
                continue
            try:
                glyph, adv_w = copy_glyph_scaled(src["font"], gname, src["scale"])
            except Exception as exc:
                erros.append(f"0x{byte_val:02X} em {os.path.basename(src['path'])}: {exc!r}")
                continue
            out_gname = f"sym_{byte_val:02X}"
            glyph_order.append(out_gname)
            glyf_dict[out_gname] = glyph
            # Calcular bounds se existirem
            glyph.recalcBounds(None)
            lsb = int(getattr(glyph, "xMin", 0) or 0)
            y_max = int(getattr(glyph, "yMax", 0) or 0)
            y_min = int(getattr(glyph, "yMin", 0) or 0)
            if y_max > max_y:
                max_y = y_max
            if y_min < min_y:
                min_y = y_min
            metrics[out_gname] = (adv_w, lsb)
            cmap_3_0[0xF000 + byte_val] = out_gname
            cmap_1_0[byte_val] = out_gname
            used_sources.add(os.path.basename(src["path"]))
            found = True
            break

        if not found:
            missing.append((byte_val, uni, f"U+{uni:04X} ausente nas fontes livres"))

    if erros:
        print(f"[AVISO] {family_name}: {len(erros)} erro(s) ao copiar; primeiro: {erros[0]}", file=sys.stderr)
    # Quase tudo ausente = defeito, nao limitacao das fontes: nao instalar fonte vazia
    if len(glyph_order) - 1 < sum(v is not None for v in code_map.values()) / 2:
        raise RuntimeError(f"{family_name}: so {len(glyph_order)} desenhos; fonte nao gerada")

    ascent = max(850, max_y)
    descent = min(-200, min_y)

    fb = FontBuilder(UPM, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(cmap_3_0)
    fb.setupGlyf(glyf_dict)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=ascent, descent=descent)
    fb.setupNameTable({
        "familyName": family_name,
        "styleName": "Regular",
        "uniqueFontIdentifier": f"Win11Livre-{ps_name}-1.0",
        "fullName": family_name,
        "psName": ps_name,
        "version": "Version 100.0",
        "licenseDescription": "Gerada neste computador a partir de fontes livres; ver FONTES-RELATORIO.txt",
    })
    fb.setupOS2(
        sTypoAscender=ascent,
        sTypoDescender=descent,
        sTypoLineGap=0,
        usWinAscent=ascent,
        usWinDescent=abs(descent),
        sxHeight=500,
        sCapHeight=700,
        ulCodePageRange1=0x80000000,  # Bit 31: Symbol Character Set
        ulCodePageRange2=0,
    )
    fb.setupPost()
    # O Wine fica com a fonte de maior versao quando ha duas da mesma familia
    # (a dele nao tem as carinhas); por isso a versao alta.
    fb.font["head"].fontRevision = 100.0

    # Substituir cmap para garantir subtable (3, 0) Symbol e (1, 0) Mac Roman
    cmap_tbl = newTable("cmap")
    cmap_tbl.tableVersion = 0
    sub_3_0 = CmapSubtable.newSubtable(4)
    sub_3_0.platformID = 3
    sub_3_0.platEncID = 0
    sub_3_0.language = 0
    sub_3_0.cmap = cmap_3_0

    sub_1_0 = CmapSubtable.newSubtable(0)
    sub_1_0.platformID = 1
    sub_1_0.platEncID = 0
    sub_1_0.language = 0
    sub_1_0.cmap = cmap_1_0

    cmap_tbl.tables = [sub_1_0, sub_3_0]
    fb.font["cmap"] = cmap_tbl

    # Garantir bit 31 ativo mesmo se setupOS2 alterar versao
    fb.font["OS/2"].ulCodePageRange1 |= 0x80000000

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    fb.font.save(out_path)

    return {
        "family": family_name,
        "path": out_path,
        "total_slots": 0x100 - 0x20,
        "generated": len(cmap_1_0),
        "missing": missing,
        "used_sources": sorted(used_sources),
    }


def main():
    parser = argparse.ArgumentParser(description="Gera fontes de simbolos livres para Wine.")
    parser.add_argument(
        "--out-dir",
        default=os.path.expanduser("~/.local/share/win11-programas/fontes"),
        help="Diretorio de saida para os arquivos .ttf e relatorio.",
    )
    args = parser.parse_args()
    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)

    font_paths = find_source_fonts()
    if not font_paths:
        sys.stderr.write("Erro: nenhuma fonte livre encontrada em /usr/share/fonts.\n")
        return 1

    sources = []
    rfn_notes = []
    for p in font_paths:
        try:
            tt = TTFont(p)
            cmap = tt.getBestCmap() or {}
            if not cmap:
                continue
            upm = tt["head"].unitsPerEm or UPM
            sources.append({
                "path": p,
                "font": tt,
                "cmap": cmap,
                "scale": float(UPM) / float(upm),
            })
            rfn_notes.append(inspect_rfn(tt, p))
        except Exception as e:
            sys.stderr.write(f"Aviso: ignorando {p}: {e}\n")

    if not sources:
        sys.stderr.write("Erro: nenhuma fonte livre valida com cmap encontrada.\n")
        return 1

    targets = [
        ("Wingdings", "WingdingsLivre", WINGDINGS_MAP, "Wingdings.ttf"),
        ("Webdings", "WebdingsLivre", WEBDINGS_MAP, "Webdings.ttf"),
        ("Symbol", "SymbolLivre", SYMBOL_MAP, "Symbol.ttf"),
    ]

    reports = []
    for family, ps_name, cmap_def, filename in targets:
        out_path = os.path.join(out_dir, filename)
        rep = build_symbol_font(family, ps_name, cmap_def, sources, out_path)
        reports.append(rep)
        print(
            f"[OK] {family}: {rep['generated']}/{rep['total_slots']} glifos "
            f"-> {out_path} (ausentes: {len(rep['missing'])})"
        )

    # Relatorio detalhado (incluindo RFN e glifos ausentes)
    relatorio_path = os.path.join(out_dir, "FONTES-RELATORIO.txt")
    with open(relatorio_path, "w", encoding="utf-8") as f:
        f.write("RELATORIO DE GERACAO DAS FONTES DE SIMBOLOS\n")
        f.write("===========================================\n\n")
        f.write("Fontes livres analisadas:\n")
        for info in rfn_notes:
            rfn_str = "SIM (verificar antes de redistribuir)" if info["rfn"] else "Nao detectado"
            f.write(f"- {info['path']} | RFN: {rfn_str}\n")
            if info["rfn_text"]:
                f.write(f"  Trecho: {info['rfn_text']}\n")
        f.write("\n")

        for rep in reports:
            f.write(f"## {rep['family']} ({os.path.basename(rep['path'])})\n")
            f.write(f"Gerados: {rep['generated']}/{rep['total_slots']}\n")
            f.write(f"Fontes usadas: {', '.join(rep['used_sources']) or 'nenhuma'}\n")
            if rep["missing"]:
                f.write("Code points sem glifo (nao substituidos em silencio):\n")
                for b, uni, reason in rep["missing"]:
                    uni_txt = f"U+{uni:04X}" if uni is not None else "-"
                    f.write(f"  0x{b:02X} ({uni_txt}): {reason}\n")
            else:
                f.write("Todos os code points gerados!\n")
            f.write("\n")

    # Copiar/atualizar FONTES-LICENCA.txt junto as fontes
    script_lic = Path(__file__).resolve().parent / "FONTES-LICENCA.txt"
    out_lic = Path(out_dir) / "FONTES-LICENCA.txt"
    if script_lic.is_file() and script_lic.resolve() != out_lic.resolve():
        out_lic.write_text(script_lic.read_text(encoding="utf-8"), encoding="utf-8")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
