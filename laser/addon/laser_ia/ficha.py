"""Núcleo do addon laser_ia: exporta o projeto para ficha.json e aplica mudanças."""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import math
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from raygeo.geo import Matrix

from rayforge.core.color import (
    COLOR_PALETTE,
    normalize_color,
    pick_unused_color,
)
from rayforge.core.layer import Layer
from rayforge.core.step import Step
from rayforge.core.step_registry import step_registry
from rayforge.core.undo import (
    ChangePropertyCommand,
    DictItemCommand,
    ListItemCommand,
    ReorderListCommand,
)
from rayforge.core.vectorization_spec import PassthroughSpec
from rayforge.core.workpiece import WorkPiece

logger = logging.getLogger(__name__)

# Tipos de operação permitidos (laser_essentials, exceto MaterialTestStep).
TIPOS_OPERACAO: dict[str, str] = {
    "ContourStep": "Contorno",
    "EngraveStep": "Gravação",
    "FrameStep": "Moldura",
    "ShrinkWrapStep": "Envoltória",
    "OffsetFillStep": "Preenchimento por contorno",
    "WavefrontStep": "Frente de onda",
}

OBSERVACAO_FICHA = (
    "origem 0,0 no canto inferior esquerdo; x para a direita, y para cima; "
    "medidas em mm; x_mm/y_mm = canto inferior esquerdo da peca"
)

# Limites de segurança do contrato.
MAX_PASSADAS = 20
MIN_MEDIDA_MM = 0.1
MAX_MEDIDA_MM = 5000.0
MIN_POS_MM = -5000.0
MAX_POS_MM = 5000.0
MAX_NOVAS_PECAS = 200
MAX_SVG_NOVO_BYTES = 5 * 1024 * 1024
MAX_SVG_DESENHO_BYTES = 300 * 1024
MAX_ANGULO_GRAUS = 3600.0

TEXTO_LEIA = """# Guia rápido da ficha do projeto (Rayforge)

Você está ajudando a editar um projeto de corte/gravação a laser aberto no Rayforge.
Trabalhe **somente** lendo e editando arquivos desta pasta: `ficha.json`, `desenhos/` e `novos/`.
Nunca execute comandos nem acesse arquivos fora desta pasta.

## Sistema de coordenadas
- Origem `(0, 0)` no **canto inferior esquerdo** da mesa.
- `x` cresce para a **direita**; `y` cresce para **cima**.
- Todas as medidas estão em **milímetros (mm)**.
- `x_mm` e `y_mm` indicam o **canto inferior esquerdo** da peça.
- `angulo_graus` é a rotação da peça em graus.
- Em arquivos SVG (`desenhos/*.svg` e `novos/*.svg`), o eixo Y aponta para **baixo** (padrão SVG).

## Estrutura de `ficha.json`
- `mesa_mm`: largura e altura úteis da máquina (somente leitura).
- `maquina`: nome, `velocidade_max_mm_min` e `potencia_w` (somente leitura).
- `camadas`: lista de camadas do projeto, cada uma com:
  - `id`: identificador da camada (não altere para camadas existentes).
  - `nome`: nome da camada.
  - `visivel`: `true` ou `false`.
  - `cor`: cor hexadecimal `#rrggbb`.
  - `operacoes`: lista de operações de laser da camada.
  - `pecas`: lista de peças da camada (`desenho` aponta para `desenhos/<id>.svg` ou `null`).
- `novas_pecas`: lista de desenhos SVG novos a importar ou substituir.

## Operações permitidas
Ao criar uma nova operação, omita `"id"` e use um destes `"tipo"`:
- `ContourStep` — Contorno (corte ou risco vetorial)
- `EngraveStep` — Gravação (raster)
- `FrameStep` — Moldura
- `ShrinkWrapStep` — Envoltória
- `OffsetFillStep` — Preenchimento por contorno
- `WavefrontStep` — Frente de onda

Operações existentes com `"somente_leitura": true` **não** podem ser alteradas, removidas nem criadas.

## Campos editáveis em operações
- `nome`: texto
- `ativa`: `true` ou `false`
- `velocidade_corte`: número `> 0` e `<= velocidade_max_mm_min` (mm/min)
- `velocidade_deslocamento`: número `> 0` e `<= velocidade_max_mm_min` (mm/min)
- `potencia_pct`: número de `0` a `100` (%)
- `passadas`: inteiro de `1` a `20` (só se o campo já existir na operação)
- `ar`: `true` ou `false` (assistência de ar, se suportado)

## O que você pode fazer
1. **Alterar campos** de camadas, operações e peças existentes.
2. **Apagar** peça, operação ou camada removendo-a da lista (nunca apague a última camada).
3. **Mover peça entre camadas** tirando-a de `pecas` de uma camada e colocando-a em `pecas` de outra (mantendo o `id`).
4. **Criar camada ou operação** adicionando um item **sem** `"id"` na lista correspondente.
5. **Adicionar desenho novo**: salve um arquivo `.svg` (até 5 MB, com `width` e `height` em `mm`, ex.: `width="50mm" height="50mm"`) dentro de `novos/` e adicione um item em `novas_pecas`:
   ```json
   {"arquivo": "novos/estrela.svg", "camada": "<nome ou id>", "x_mm": 10, "y_mm": 10, "nome": "Estrela"}
   ```
6. **Substituir o desenho de uma peça existente**: salve o novo SVG em `novos/` e inclua `"substitui": "<id da peca>"`:
   ```json
   {"arquivo": "novos/novo.svg", "substitui": "<id da peca>", "nome": "Peça atualizada"}
   ```

## Regras importantes
- Campo ausente significa "sem mudança".
- Não invente nem altere `"id"` de itens existentes.
- Não deixe `"camadas"` ausente ou vazio, nem salve JSON inválido.
- Mantenha peças dentro da mesa (`0.1` a `5000 mm` de tamanho; `-5000` a `5000 mm` de posição).
- Nunca há comandos para ligar, mover ou enquadrar o laser aqui.
- Responda de forma curta, em português, dizendo o que foi alterado (sem caminhos nem links de arquivo).
"""


@dataclass
class Plano:
    """Resultado validado da comparação entre a ficha editada e a original."""

    mudancas: list[str] = field(default_factory=list)
    recusadas: list[str] = field(default_factory=list)
    erro: str | None = None
    ops: list[dict[str, Any]] = field(default_factory=list)
    novas: list[dict[str, Any]] = field(default_factory=list)

    @property
    def vazio(self) -> bool:
        return not self.ops and not self.novas


# ---------------------------------------------------------------------------
# Utilidades de validação e leitura de modelo
# ---------------------------------------------------------------------------


def _num_valido(
    valor: Any, minimo: float, maximo: float, exclusivo_min: bool = False
) -> float | None:
    """Valida número finito (rejeita bool, NaN, Inf e fora do intervalo)."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    f = float(valor)
    if not math.isfinite(f):
        return None
    if exclusivo_min:
        if f <= minimo or f > maximo:
            return None
    else:
        if f < minimo or f > maximo:
            return None
    return f


def _int_valido(valor: Any, minimo: int, maximo: int) -> int | None:
    """Valida inteiro (rejeita bool e valores com parte fracionária)."""
    if isinstance(valor, bool):
        return None
    if isinstance(valor, int):
        v = valor
    elif isinstance(valor, float) and math.isfinite(valor) and valor.is_integer():
        v = int(valor)
    else:
        return None
    if v < minimo or v > maximo:
        return None
    return v


def _arred(valor: float, casas: int = 2) -> float:
    return round(float(valor), casas)


def _fmt_num(valor: float) -> str:
    if abs(valor - round(valor)) < 1e-6:
        return str(int(round(valor)))
    return f"{valor:.2f}".rstrip("0").rstrip(".")


def _aprox(a: Any, b: Any, tol: float = 1e-4) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= tol
    return a == b


def _info_maquina(editor: Any) -> tuple[dict[str, float], dict[str, Any], float, float]:
    """Lê dimensões e limites da máquina ativa (com fallbacks seguros)."""
    machine = getattr(getattr(editor, "context", None), "machine", None)
    largura, altura = 300.0, 300.0
    nome = "Laser"
    vel_max_corte = 6000.0
    vel_max_desloc = 6000.0
    potencia_w: float | None = None

    if machine is not None:
        nome = str(getattr(machine, "name", "") or "Laser")
        extents = getattr(machine, "axis_extents", None)
        if extents and len(extents) == 2:
            largura = float(extents[0])
            altura = float(extents[1])
        mc = getattr(machine, "max_cut_speed", None)
        if isinstance(mc, (int, float)) and mc > 0:
            vel_max_corte = float(mc)
        mt = getattr(machine, "max_travel_speed", None)
        if isinstance(mt, (int, float)) and mt > 0:
            vel_max_desloc = float(mt)
        try:
            head = machine.get_default_laser_head()
            if head is not None and hasattr(head, "effective_max_power_watts"):
                pw = head.effective_max_power_watts()
                if isinstance(pw, (int, float)) and pw > 0:
                    potencia_w = _arred(float(pw), 2)
        except Exception:
            logger.debug("Não foi possível ler a potência da cabeça laser.")

    vel_max = max(vel_max_corte, vel_max_desloc)
    mesa = {"largura": _arred(largura, 2), "altura": _arred(altura, 2)}
    maq: dict[str, Any] = {
        "nome": nome,
        "velocidade_max_mm_min": _arred(vel_max, 0),
    }
    if potencia_w is not None:
        maq["potencia_w"] = potencia_w
    return mesa, maq, vel_max_corte, vel_max_desloc


def _multipass_dict(step: Step) -> dict[str, Any] | None:
    """Devolve o dicionário MultiPassTransformer de per_step_transformers_dicts."""
    for d in getattr(step, "per_step_transformers_dicts", []) or []:
        if isinstance(d, dict) and d.get("name") == "MultiPassTransformer":
            return d
    return None


def _passadas_do_step(step: Step) -> int | None:
    mp = _multipass_dict(step)
    if mp is None:
        return None
    passes = mp.get("passes", 1)
    if isinstance(passes, bool) or not isinstance(passes, (int, float)):
        return 1
    if not mp.get("enabled", True):
        return 1
    return max(1, int(round(passes)))


def _desenho_svg_da_peca(wp: WorkPiece) -> str | None:
    """Gera SVG em mm (Y para baixo) a partir da geometria vetorial da peça."""
    try:
        geo = wp.get_world_geometry()
        if geo is None or geo.is_empty():
            geo = wp.world_space_boundaries
        if geo is None or geo.is_empty():
            return None

        min_x, min_y, max_x, max_y = geo.rect()
        w = max_x - min_x
        h = max_y - min_y
        if not (math.isfinite(w) and math.isfinite(h)) or w <= 0 or h <= 0:
            return None

        dados = geo.to_dict()
        cmds = dados.get("commands") if isinstance(dados, dict) else None
        if not cmds:
            return None

        def tx(x: float) -> float:
            return x - min_x

        def ty(y: float) -> float:
            # Converte Y para cima (Rayforge) em Y para baixo (SVG).
            return max_y - y

        partes: list[str] = []
        cur_x, cur_y = 0.0, 0.0

        for cmd in cmds:
            if not cmd:
                continue
            op = cmd[0]
            if op == "Z":
                partes.append("Z")
                continue
            if len(cmd) < 3:
                continue
            if op == "M":
                x, y = float(cmd[1]), float(cmd[2])
                partes.append(f"M {tx(x):.3f} {ty(y):.3f}")
                cur_x, cur_y = x, y
            elif op == "L":
                x, y = float(cmd[1]), float(cmd[2])
                partes.append(f"L {tx(x):.3f} {ty(y):.3f}")
                cur_x, cur_y = x, y
            elif op == "A" and len(cmd) >= 10:
                ex, ey = float(cmd[1]), float(cmd[2])
                ci, cj = float(cmd[4]), float(cmd[5])
                cw = bool(cmd[9])
                cx, cy = cur_x + ci, cur_y + cj
                r = math.hypot(ci, cj)
                if r <= 1e-9:
                    partes.append(f"L {tx(ex):.3f} {ty(ey):.3f}")
                else:
                    ang_s = math.atan2(cur_y - cy, cur_x - cx)
                    ang_e = math.atan2(ey - cy, ex - cx)
                    if cw:
                        delta = (ang_s - ang_e) % (2.0 * math.pi)
                    else:
                        delta = (ang_e - ang_s) % (2.0 * math.pi)
                    large_arc = 1 if delta > math.pi else 0
                    # No espaço Y-down do SVG, o sentido horário inverte.
                    sweep = 1 if cw else 0
                    partes.append(
                        f"A {r:.3f} {r:.3f} 0 {large_arc} {sweep} "
                        f"{tx(ex):.3f} {ty(ey):.3f}"
                    )
                cur_x, cur_y = ex, ey
            elif op in ("C", "B") and len(cmd) >= 10:
                ex, ey = float(cmd[1]), float(cmd[2])
                c1x, c1y = float(cmd[4]), float(cmd[5])
                c2x, c2y = float(cmd[7]), float(cmd[8])
                partes.append(
                    f"C {tx(c1x):.3f} {ty(c1y):.3f} "
                    f"{tx(c2x):.3f} {ty(c2y):.3f} "
                    f"{tx(ex):.3f} {ty(ey):.3f}"
                )
                cur_x, cur_y = ex, ey
            else:
                x, y = float(cmd[1]), float(cmd[2])
                partes.append(f"L {tx(x):.3f} {ty(y):.3f}")
                cur_x, cur_y = x, y

        if not partes:
            return None

        d_attr = " ".join(partes)
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{w:.3f}mm" height="{h:.3f}mm" '
            f'viewBox="0 0 {w:.3f} {h:.3f}">'
            f'<path d="{d_attr}" fill="none" stroke="#000" stroke-width="0.2"/>'
            f"</svg>"
        )
        if len(svg.encode("utf-8")) > MAX_SVG_DESENHO_BYTES:
            return None
        return svg
    except Exception:
        logger.debug("Falha ao gerar SVG da peça %s", getattr(wp, "uid", "?"), exc_info=True)
        return None


def _serializar_operacao(step: Step) -> dict[str, Any]:
    tipo = step.original_step_type or type(step).__name__
    permitido = tipo in TIPOS_OPERACAO
    op: dict[str, Any] = {
        "id": step.uid,
        "tipo": tipo,
        "tipo_nome": TIPOS_OPERACAO.get(tipo, step.typelabel or tipo),
        "nome": step.name,
        "ativa": bool(step.visible),
    }
    if not permitido:
        op["somente_leitura"] = True
        return op

    op["velocidade_corte"] = _arred(step.cut_speed, 2)
    op["velocidade_deslocamento"] = _arred(step.travel_speed, 2)
    if hasattr(step, "power"):
        op["potencia_pct"] = _arred(float(step.power) * 100.0, 2)
    passadas = _passadas_do_step(step)
    if passadas is not None:
        op["passadas"] = passadas
    if hasattr(step, "air_assist"):
        op["ar"] = bool(step.air_assist)
    return op


def _serializar_peca(wp: WorkPiece, caminho_desenho: str | None) -> dict[str, Any]:
    x, y = wp.pos
    w, h = wp.size
    return {
        "id": wp.uid,
        "nome": wp.name,
        "x_mm": _arred(x, 2),
        "y_mm": _arred(y, 2),
        "largura_mm": _arred(w, 2),
        "altura_mm": _arred(h, 2),
        "angulo_graus": _arred(wp.angle, 2),
        "desenho": caminho_desenho,
    }


def _montar_ficha(
    editor: Any,
    exportar_svgs_dir: Path | None = None,
) -> dict[str, Any]:
    """Constrói o dicionário da ficha a partir do documento atual."""
    mesa, maq, _, _ = _info_maquina(editor)
    camadas_out: list[dict[str, Any]] = []

    for layer in editor.doc.layers:
        ops_out: list[dict[str, Any]] = []
        if layer.workflow:
            for step in layer.workflow.steps:
                ops_out.append(_serializar_operacao(step))

        pecas_out: list[dict[str, Any]] = []
        for wp in layer.all_workpieces:
            desenho: str | None = None
            if exportar_svgs_dir is not None:
                svg = _desenho_svg_da_peca(wp)
                if svg is not None:
                    nome_arq = f"{wp.uid}.svg"
                    (exportar_svgs_dir / nome_arq).write_text(
                        svg, encoding="utf-8"
                    )
                    desenho = f"desenhos/{nome_arq}"
            pecas_out.append(_serializar_peca(wp, desenho))

        camadas_out.append(
            {
                "id": layer.uid,
                "nome": layer.name,
                "visivel": bool(layer.visible),
                "cor": normalize_color(layer.color) or layer.color,
                "operacoes": ops_out,
                "pecas": pecas_out,
            }
        )

    return {
        "mesa_mm": mesa,
        "maquina": maq,
        "observacao": OBSERVACAO_FICHA,
        "camadas": camadas_out,
        "novas_pecas": [],
    }


def _ficha_sem_desenho(ficha: dict[str, Any]) -> dict[str, Any]:
    """Normaliza a ficha removendo o campo desenho para comparação de conflito."""
    copia = copy.deepcopy(ficha)
    copia.pop("novas_pecas", None)
    for cam in copia.get("camadas", []):
        for peca in cam.get("pecas", []):
            peca.pop("desenho", None)
    return copia


# ---------------------------------------------------------------------------
# API pública
# ---------------------------------------------------------------------------


def exportar(editor: Any, pasta: Path) -> dict[str, Any]:
    """Cria LEIA.md, ficha.json, desenhos/ e novos/ na pasta e devolve a ficha."""
    pasta = Path(pasta)
    desenhos_dir = pasta / "desenhos"
    novos_dir = pasta / "novos"
    pasta.mkdir(parents=True, exist_ok=True)
    desenhos_dir.mkdir(parents=True, exist_ok=True)
    novos_dir.mkdir(parents=True, exist_ok=True)

    # Limpa SVGs antigos de desenhos para evitar lixo de exportações anteriores.
    for arq in desenhos_dir.glob("*.svg"):
        try:
            arq.unlink()
        except OSError:
            pass

    ficha = _montar_ficha(editor, exportar_svgs_dir=desenhos_dir)

    (pasta / "LEIA.md").write_text(TEXTO_LEIA, encoding="utf-8")
    (pasta / "ficha.json").write_text(
        json.dumps(ficha, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return copy.deepcopy(ficha)


def conflito(editor: Any, original: dict[str, Any]) -> bool:
    """Retorna True se o projeto mudou desde a exportação da ficha original."""
    atual = _montar_ficha(editor, exportar_svgs_dir=None)
    return _ficha_sem_desenho(atual) != _ficha_sem_desenho(original)


def propor(editor: Any, original: dict[str, Any], pasta: Path) -> Plano:
    """Lê e valida ficha.json editada sem alterar o projeto."""
    plano = Plano()
    pasta = Path(pasta)
    ficha_path = pasta / "ficha.json"

    try:
        texto = ficha_path.read_text(encoding="utf-8")
        nova = json.loads(texto)
    except FileNotFoundError:
        plano.erro = "O arquivo ficha.json não foi encontrado."
        return plano
    except (OSError, json.JSONDecodeError) as e:
        plano.erro = f"Não foi possível ler ficha.json: {e}"
        return plano

    if not isinstance(nova, dict):
        plano.erro = "Formato inválido em ficha.json: esperado um objeto JSON."
        return plano

    camadas_novas = nova.get("camadas")
    if not isinstance(camadas_novas, list) or len(camadas_novas) == 0:
        plano.erro = (
            'A lista "camadas" está ausente ou vazia; nenhuma alteração aplicada.'
        )
        return plano

    _, _, vel_max_corte, vel_max_desloc = _info_maquina(editor)

    # Índices do estado original (por id).
    orig_camadas: dict[str, dict[str, Any]] = {}
    orig_ops: dict[str, tuple[str, dict[str, Any]]] = {}
    orig_pecas: dict[str, tuple[str, dict[str, Any]]] = {}

    for cam in original.get("camadas", []):
        cid = cam["id"]
        orig_camadas[cid] = cam
        for op in cam.get("operacoes", []):
            orig_ops[op["id"]] = (cid, op)
        for pc in cam.get("pecas", []):
            orig_pecas[pc["id"]] = (cid, pc)

    # Rastreamento do que permanece presente na ficha editada.
    camadas_vistas: set[str] = set()
    ops_vistas: set[str] = set()
    ops_movidas_recusadas: set[str] = set()
    pecas_vistas: set[str] = set()

    # Mapa nome/id -> chave da camada (id existente ou ref temporária).
    mapa_camada_ref: dict[str, str] = {}
    camadas_sobreviventes = 0

    for idx_cam, cam in enumerate(camadas_novas):
        if not isinstance(cam, dict):
            plano.recusadas.append(f"Camada #{idx_cam + 1}: formato inválido.")
            continue

        cid = cam.get("id")
        if cid is None or cid == "":
            # Nova camada
            nome_cam = str(cam.get("nome") or f"Camada {idx_cam + 1}").strip()
            if not nome_cam:
                nome_cam = f"Camada {idx_cam + 1}"
            cor_cam: str | None = None
            if "cor" in cam and cam["cor"] is not None:
                cor_cam = normalize_color(str(cam["cor"]))
                if cor_cam is None:
                    plano.recusadas.append(
                        f"Camada '{nome_cam}': cor inválida ({cam['cor']!r})."
                    )
            vis_cam = True
            if "visivel" in cam:
                if isinstance(cam["visivel"], bool):
                    vis_cam = cam["visivel"]
                else:
                    plano.recusadas.append(
                        f"Camada '{nome_cam}': 'visivel' precisa ser booleano."
                    )

            ref = f"__nova_camada_{uuid.uuid4().hex}"
            plano.ops.append(
                {
                    "acao": "criar_camada",
                    "ref": ref,
                    "nome": nome_cam,
                    "visivel": vis_cam,
                    "cor": cor_cam,
                }
            )
            plano.mudancas.append(f"Nova camada: {nome_cam}")
            camadas_sobreviventes += 1
            mapa_camada_ref[nome_cam] = ref
            mapa_camada_ref[ref] = ref
            cam_ref = ref
            orig_cam_nome = nome_cam
        else:
            if not isinstance(cid, str) or cid not in orig_camadas:
                plano.recusadas.append(f"Camada com id desconhecido: {cid!r}.")
                continue
            if cid in camadas_vistas:
                plano.recusadas.append(f"Camada duplicada ignorada: {cid}.")
                continue
            camadas_vistas.add(cid)
            camadas_sobreviventes += 1
            cam_orig = orig_camadas[cid]
            orig_cam_nome = cam_orig.get("nome", cid)
            cam_ref = cid
            mapa_camada_ref[cid] = cid
            mapa_camada_ref[orig_cam_nome] = cid

            if "nome" in cam and cam["nome"] is not None:
                novo_nome = str(cam["nome"]).strip()
                if novo_nome and novo_nome != orig_cam_nome:
                    plano.ops.append(
                        {
                            "acao": "editar_camada",
                            "layer_uid": cid,
                            "campo": "nome",
                            "valor": novo_nome,
                        }
                    )
                    plano.mudancas.append(
                        f"Camada '{orig_cam_nome}': nome -> '{novo_nome}'"
                    )
                    mapa_camada_ref[novo_nome] = cid
                    orig_cam_nome = novo_nome

            if "visivel" in cam:
                if isinstance(cam["visivel"], bool):
                    if cam["visivel"] != cam_orig.get("visivel"):
                        plano.ops.append(
                            {
                                "acao": "editar_camada",
                                "layer_uid": cid,
                                "campo": "visivel",
                                "valor": cam["visivel"],
                            }
                        )
                        estado = "visível" if cam["visivel"] else "oculta"
                        plano.mudancas.append(
                            f"Camada '{orig_cam_nome}': {estado}"
                        )
                else:
                    plano.recusadas.append(
                        f"Camada '{orig_cam_nome}': 'visivel' precisa ser booleano."
                    )

            if "cor" in cam and cam["cor"] is not None:
                nova_cor = normalize_color(str(cam["cor"]))
                if nova_cor is None:
                    plano.recusadas.append(
                        f"Camada '{orig_cam_nome}': cor inválida ({cam['cor']!r})."
                    )
                elif nova_cor != normalize_color(cam_orig.get("cor")):
                    plano.ops.append(
                        {
                            "acao": "editar_camada",
                            "layer_uid": cid,
                            "campo": "cor",
                            "valor": nova_cor,
                        }
                    )
                    plano.mudancas.append(
                        f"Camada '{orig_cam_nome}': cor {nova_cor}"
                    )

        # Operações da camada
        ops_lista = cam.get("operacoes", [])
        if ops_lista is not None and not isinstance(ops_lista, list):
            plano.recusadas.append(
                f"Camada '{orig_cam_nome}': 'operacoes' inválido."
            )
            ops_lista = []

        for op in ops_lista or []:
            if not isinstance(op, dict):
                plano.recusadas.append(
                    f"Camada '{orig_cam_nome}': operação com formato inválido."
                )
                continue
            oid = op.get("id")
            if oid is None or oid == "":
                _validar_nova_operacao(
                    op, cam_ref, orig_cam_nome, vel_max_corte, vel_max_desloc, plano
                )
            else:
                if not isinstance(oid, str) or oid not in orig_ops:
                    plano.recusadas.append(
                        f"Operação com id desconhecido: {oid!r}."
                    )
                    continue
                if oid in ops_vistas:
                    plano.recusadas.append(
                        f"Operação duplicada ignorada: {oid}."
                    )
                    continue
                orig_cid, op_orig = orig_ops[oid]
                if orig_cid != cam_ref:
                    plano.recusadas.append(
                        f"Operação '{op_orig.get('nome', oid)}' não pode ser movida entre camadas."
                    )
                    ops_movidas_recusadas.add(oid)
                    continue
                ops_vistas.add(oid)
                _validar_edicao_operacao(
                    op, op_orig, oid, vel_max_corte, vel_max_desloc, plano
                )

        # Peças da camada
        pecas_lista = cam.get("pecas", [])
        if pecas_lista is not None and not isinstance(pecas_lista, list):
            plano.recusadas.append(
                f"Camada '{orig_cam_nome}': 'pecas' inválido."
            )
            pecas_lista = []

        for pc in pecas_lista or []:
            if not isinstance(pc, dict):
                plano.recusadas.append(
                    f"Camada '{orig_cam_nome}': peça com formato inválido."
                )
                continue
            pid = pc.get("id")
            if not isinstance(pid, str) or pid not in orig_pecas:
                plano.recusadas.append(
                    f"Peça com id desconhecido ou sem id (use novas_pecas): {pid!r}."
                )
                continue
            if pid in pecas_vistas:
                plano.recusadas.append(f"Peça duplicada ignorada: {pid}.")
                continue
            pecas_vistas.add(pid)
            orig_cid, pc_orig = orig_pecas[pid]
            _validar_edicao_peca(
                pc, pc_orig, pid, orig_cid, cam_ref, orig_cam_nome, plano
            )

    if camadas_sobreviventes == 0:
        plano.erro = (
            "Nenhuma camada válida permaneceu em ficha.json; "
            "nenhuma alteração aplicada."
        )
        plano.ops.clear()
        plano.mudancas.clear()
        return plano

    # Remoções (peças, operações, camadas ausentes).
    camadas_remover = [
        cid for cid in orig_camadas if cid not in camadas_vistas
    ]
    camadas_protegidas: set[str] = set()
    for oid, (orig_cid, op_orig) in orig_ops.items():
        if orig_cid in camadas_remover and op_orig.get("somente_leitura"):
            if orig_cid not in camadas_protegidas:
                plano.recusadas.append(
                    f"Camada '{orig_camadas[orig_cid].get('nome', orig_cid)}' "
                    f"não pode ser removida pois contém operação somente leitura "
                    f"'{op_orig.get('nome', oid)}'."
                )
                camadas_protegidas.add(orig_cid)
    if camadas_protegidas:
        camadas_remover = [
            cid for cid in camadas_remover if cid not in camadas_protegidas
        ]

    for pid, (orig_cid, pc_orig) in orig_pecas.items():
        if (
            pid not in pecas_vistas
            and orig_cid not in camadas_remover
            and orig_cid not in camadas_protegidas
        ):
            plano.ops.append({"acao": "remover_peca", "wp_uid": pid})
            plano.mudancas.append(f"Remover peça '{pc_orig.get('nome', pid)}'")

    for oid, (orig_cid, op_orig) in orig_ops.items():
        if oid in ops_vistas:
            continue
        if orig_cid in camadas_remover or orig_cid in camadas_protegidas:
            continue
        if op_orig.get("somente_leitura"):
            plano.recusadas.append(
                f"Operação somente leitura '{op_orig.get('nome', oid)}' "
                "não pode ser removida."
            )
            continue
        if oid in ops_movidas_recusadas:
            continue
        plano.ops.append({"acao": "remover_operacao", "step_uid": oid})
        plano.mudancas.append(
            f"Remover operação '{op_orig.get('nome', oid)}'"
        )

    for cid in camadas_remover:
        if len(orig_camadas) - len(
            [o for o in plano.ops if o["acao"] == "remover_camada"]
        ) <= 1 and not any(o["acao"] == "criar_camada" for o in plano.ops):
            plano.recusadas.append(
                f"Camada '{orig_camadas[cid].get('nome', cid)}': "
                "não é permitido apagar a última camada."
            )
            continue
        plano.ops.append({"acao": "remover_camada", "layer_uid": cid})
        plano.mudancas.append(
            f"Remover camada '{orig_camadas[cid].get('nome', cid)}'"
        )

    # Novas peças (SVGs em novos/).
    _validar_novas_pecas(
        nova.get("novas_pecas"), pasta, orig_pecas, mapa_camada_ref, plano
    )

    return plano


def _validar_nova_operacao(
    op: dict[str, Any],
    cam_ref: str,
    cam_nome: str,
    vel_max_corte: float,
    vel_max_desloc: float,
    plano: Plano,
) -> None:
    tipo = op.get("tipo")
    if not isinstance(tipo, str) or tipo not in TIPOS_OPERACAO:
        plano.recusadas.append(
            f"Nova operação na camada '{cam_nome}': tipo não permitido ({tipo!r})."
        )
        return

    rotulo = TIPOS_OPERACAO[tipo]
    params: dict[str, Any] = {}
    if "nome" in op and op["nome"] is not None:
        nome_op = str(op["nome"]).strip()
        if nome_op:
            params["nome"] = nome_op
    if "ativa" in op:
        if isinstance(op["ativa"], bool):
            params["ativa"] = op["ativa"]
        else:
            plano.recusadas.append(
                f"Nova operação {rotulo}: 'ativa' precisa ser booleano."
            )

    vc = op.get("velocidade_corte")
    if vc is not None:
        val = _num_valido(vc, 1.0, vel_max_corte)
        if val is None:
            plano.recusadas.append(
                f"Nova operação {rotulo}: velocidade de corte inválida ({vc!r}, "
                f"máx {_fmt_num(vel_max_corte)} mm/min)."
            )
        else:
            params["velocidade_corte"] = int(round(val))

    vd = op.get("velocidade_deslocamento")
    if vd is not None:
        val = _num_valido(vd, 1.0, vel_max_desloc)
        if val is None:
            plano.recusadas.append(
                f"Nova operação {rotulo}: velocidade de deslocamento inválida "
                f"({vd!r}, máx {_fmt_num(vel_max_desloc)} mm/min)."
            )
        else:
            params["velocidade_deslocamento"] = int(round(val))

    pot = op.get("potencia_pct")
    if pot is not None:
        val = _num_valido(pot, 0.0, 100.0)
        if val is None:
            plano.recusadas.append(
                f"Nova operação {rotulo}: potência inválida ({pot!r}, 0..100%)."
            )
        else:
            params["potencia_pct"] = val

    pas = op.get("passadas")
    if pas is not None:
        val = _int_valido(pas, 1, MAX_PASSADAS)
        if val is None:
            plano.recusadas.append(
                f"Nova operação {rotulo}: passadas inválidas ({pas!r}, 1..{MAX_PASSADAS})."
            )
        else:
            params["passadas"] = val

    if "ar" in op and op["ar"] is not None:
        if isinstance(op["ar"], bool):
            params["ar"] = op["ar"]
        else:
            plano.recusadas.append(
                f"Nova operação {rotulo}: 'ar' precisa ser booleano."
            )

    plano.ops.append(
        {
            "acao": "criar_operacao",
            "cam_ref": cam_ref,
            "tipo": tipo,
            "params": params,
        }
    )
    nome_exib = params.get("nome") or rotulo
    plano.mudancas.append(f"Nova operação '{nome_exib}' em '{cam_nome}'")


def _validar_edicao_operacao(
    op: dict[str, Any],
    op_orig: dict[str, Any],
    oid: str,
    vel_max_corte: float,
    vel_max_desloc: float,
    plano: Plano,
) -> None:
    nome_exib = op_orig.get("nome") or op_orig.get("tipo_nome") or oid
    if op_orig.get("somente_leitura"):
        # Operação somente leitura nunca pode ser alterada.
        for campo in (
            "nome",
            "ativa",
            "velocidade_corte",
            "velocidade_deslocamento",
            "potencia_pct",
            "passadas",
            "ar",
        ):
            if campo in op and not _aprox(op[campo], op_orig.get(campo)):
                plano.recusadas.append(
                    f"Operação somente leitura '{nome_exib}': não pode ser alterada."
                )
                break
        return

    mudancas_op: dict[str, Any] = {}

    if "nome" in op and op["nome"] is not None:
        novo_nome = str(op["nome"]).strip()
        if novo_nome and novo_nome != op_orig.get("nome"):
            mudancas_op["nome"] = novo_nome
            plano.mudancas.append(f"{nome_exib}: nome -> '{novo_nome}'")
            nome_exib = novo_nome

    if "ativa" in op:
        if isinstance(op["ativa"], bool):
            if op["ativa"] != op_orig.get("ativa"):
                mudancas_op["ativa"] = op["ativa"]
                plano.mudancas.append(
                    f"{nome_exib}: {'ativada' if op['ativa'] else 'desativada'}"
                )
        else:
            plano.recusadas.append(
                f"{nome_exib}: 'ativa' precisa ser booleano."
            )

    if "velocidade_corte" in op:
        vc = op["velocidade_corte"]
        val = _num_valido(vc, 1.0, vel_max_corte)
        if val is None:
            plano.recusadas.append(
                f"{nome_exib}: velocidade de corte inválida ({vc!r}, "
                f"máx {_fmt_num(vel_max_corte)} mm/min)."
            )
        elif not _aprox(val, op_orig.get("velocidade_corte"), tol=0.5):
            mudancas_op["velocidade_corte"] = int(round(val))
            plano.mudancas.append(
                f"{nome_exib}: velocidade de corte "
                f"{_fmt_num(op_orig.get('velocidade_corte', 0))} -> "
                f"{_fmt_num(round(val))} mm/min"
            )

    if "velocidade_deslocamento" in op:
        vd = op["velocidade_deslocamento"]
        val = _num_valido(vd, 1.0, vel_max_desloc)
        if val is None:
            plano.recusadas.append(
                f"{nome_exib}: velocidade de deslocamento inválida ({vd!r}, "
                f"máx {_fmt_num(vel_max_desloc)} mm/min)."
            )
        elif not _aprox(val, op_orig.get("velocidade_deslocamento"), tol=0.5):
            mudancas_op["velocidade_deslocamento"] = int(round(val))
            plano.mudancas.append(
                f"{nome_exib}: deslocamento "
                f"{_fmt_num(op_orig.get('velocidade_deslocamento', 0))} -> "
                f"{_fmt_num(round(val))} mm/min"
            )

    if "potencia_pct" in op and "potencia_pct" in op_orig:
        pot = op["potencia_pct"]
        val = _num_valido(pot, 0.0, 100.0)
        if val is None:
            plano.recusadas.append(
                f"{nome_exib}: potência inválida ({pot!r}, 0..100%)."
            )
        elif not _aprox(val, op_orig.get("potencia_pct"), tol=0.05):
            mudancas_op["potencia_pct"] = val
            plano.mudancas.append(
                f"{nome_exib}: potência {_fmt_num(op_orig['potencia_pct'])}% "
                f"-> {_fmt_num(val)}%"
            )

    if "passadas" in op:
        if "passadas" not in op_orig:
            plano.recusadas.append(
                f"{nome_exib}: esta operação não suporta passadas."
            )
        else:
            pas = op["passadas"]
            val = _int_valido(pas, 1, MAX_PASSADAS)
            if val is None:
                plano.recusadas.append(
                    f"{nome_exib}: passadas inválidas ({pas!r}, 1..{MAX_PASSADAS})."
                )
            elif val != op_orig.get("passadas"):
                mudancas_op["passadas"] = val
                plano.mudancas.append(
                    f"{nome_exib}: passadas {op_orig['passadas']} -> {val}"
                )

    if "ar" in op and "ar" in op_orig:
        if isinstance(op["ar"], bool):
            if op["ar"] != op_orig.get("ar"):
                mudancas_op["ar"] = op["ar"]
                plano.mudancas.append(
                    f"{nome_exib}: ar {'ligado' if op['ar'] else 'desligado'}"
                )
        else:
            plano.recusadas.append(f"{nome_exib}: 'ar' precisa ser booleano.")

    if mudancas_op:
        plano.ops.append(
            {
                "acao": "editar_operacao",
                "step_uid": oid,
                "campos": mudancas_op,
            }
        )


def _validar_edicao_peca(
    pc: dict[str, Any],
    pc_orig: dict[str, Any],
    pid: str,
    orig_cid: str,
    cam_ref: str,
    cam_nome: str,
    plano: Plano,
) -> None:
    nome_exib = pc_orig.get("nome") or pid

    if cam_ref != orig_cid:
        plano.ops.append(
            {
                "acao": "mover_peca",
                "wp_uid": pid,
                "cam_ref": cam_ref,
            }
        )
        plano.mudancas.append(f"Mover '{nome_exib}' para '{cam_nome}'")

    if "nome" in pc and pc["nome"] is not None:
        novo_nome = str(pc["nome"]).strip()
        if novo_nome and novo_nome != pc_orig.get("nome"):
            plano.ops.append(
                {
                    "acao": "renomear_peca",
                    "wp_uid": pid,
                    "valor": novo_nome,
                }
            )
            plano.mudancas.append(f"Peça '{nome_exib}': nome -> '{novo_nome}'")
            nome_exib = novo_nome

    transform: dict[str, float] = {}

    for campo, rotulo, vmin, vmax in (
        ("x_mm", "X", MIN_POS_MM, MAX_POS_MM),
        ("y_mm", "Y", MIN_POS_MM, MAX_POS_MM),
        ("largura_mm", "largura", MIN_MEDIDA_MM, MAX_MEDIDA_MM),
        ("altura_mm", "altura", MIN_MEDIDA_MM, MAX_MEDIDA_MM),
        ("angulo_graus", "ângulo", -MAX_ANGULO_GRAUS, MAX_ANGULO_GRAUS),
    ):
        if campo not in pc:
            continue
        raw = pc[campo]
        val = _num_valido(raw, vmin, vmax)
        if val is None:
            plano.recusadas.append(
                f"Peça '{nome_exib}': {rotulo} inválido ({raw!r})."
            )
            continue
        orig_val = pc_orig.get(campo, 0.0)
        if not _aprox(val, orig_val, tol=0.01):
            transform[campo] = val
            unidade = "°" if campo == "angulo_graus" else " mm"
            plano.mudancas.append(
                f"Peça '{nome_exib}': {rotulo} "
                f"{_fmt_num(orig_val)}{unidade} -> {_fmt_num(val)}{unidade}"
            )

    if transform:
        plano.ops.append(
            {
                "acao": "transformar_peca",
                "wp_uid": pid,
                "campos": transform,
            }
        )


def _resolver_svg_novo(pasta: Path, rel: Any) -> tuple[Path | None, str | None]:
    """Garante que o arquivo SVG esteja dentro de pasta/novos e tenha <= 5 MB."""
    if not isinstance(rel, str) or not rel.strip():
        return None, "campo 'arquivo' ausente ou inválido."
    novos_dir = (pasta / "novos").resolve()
    caminho = (pasta / rel).resolve()
    try:
        caminho.relative_to(novos_dir)
    except ValueError:
        return None, f"arquivo '{rel}' deve estar dentro de novos/."
    if caminho.suffix.lower() != ".svg":
        return None, f"arquivo '{rel}' não é SVG."
    if not caminho.is_file():
        return None, f"arquivo '{rel}' não encontrado."
    try:
        tamanho = caminho.stat().st_size
    except OSError as e:
        return None, f"erro ao acessar '{rel}': {e}"
    if tamanho == 0:
        return None, f"arquivo '{rel}' está vazio."
    if tamanho > MAX_SVG_NOVO_BYTES:
        return None, f"arquivo '{rel}' excede o limite de 5 MB."
    return caminho, None


def _validar_novas_pecas(
    novas_lista: Any,
    pasta: Path,
    orig_pecas: dict[str, tuple[str, dict[str, Any]]],
    mapa_camada_ref: dict[str, str],
    plano: Plano,
) -> None:
    if novas_lista is None:
        return
    if not isinstance(novas_lista, list):
        plano.recusadas.append('Campo "novas_pecas" inválido (esperada lista).')
        return

    if len(novas_lista) > MAX_NOVAS_PECAS:
        plano.recusadas.append(
            f"Limite de {MAX_NOVAS_PECAS} peças novas excedido; "
            f"apenas as primeiras {MAX_NOVAS_PECAS} serão consideradas."
        )
        novas_lista = novas_lista[:MAX_NOVAS_PECAS]

    for idx, item in enumerate(novas_lista):
        if not isinstance(item, dict):
            plano.recusadas.append(
                f"Nova peça #{idx + 1}: formato inválido."
            )
            continue

        caminho, err = _resolver_svg_novo(pasta, item.get("arquivo"))
        if err or caminho is None:
            plano.recusadas.append(f"Nova peça #{idx + 1}: {err}")
            continue

        substitui = item.get("substitui")
        if substitui is not None:
            if not isinstance(substitui, str) or substitui not in orig_pecas:
                plano.recusadas.append(
                    f"Desenho '{caminho.name}': 'substitui' com id desconhecido ({substitui!r})."
                )
                continue

        cam_ref: str | None = None
        cam_raw = item.get("camada")
        if cam_raw is not None and cam_raw != "":
            if isinstance(cam_raw, str) and cam_raw in mapa_camada_ref:
                cam_ref = mapa_camada_ref[cam_raw]
            else:
                plano.recusadas.append(
                    f"Desenho '{caminho.name}': camada '{cam_raw}' desconhecida "
                    "(será usada a camada padrão)."
                )

        x_mm: float | None = None
        y_mm: float | None = None
        if "x_mm" in item and item["x_mm"] is not None:
            x_mm = _num_valido(item["x_mm"], MIN_POS_MM, MAX_POS_MM)
            if x_mm is None:
                plano.recusadas.append(
                    f"Desenho '{caminho.name}': x_mm inválido ({item['x_mm']!r})."
                )
        if "y_mm" in item and item["y_mm"] is not None:
            y_mm = _num_valido(item["y_mm"], MIN_POS_MM, MAX_POS_MM)
            if y_mm is None:
                plano.recusadas.append(
                    f"Desenho '{caminho.name}': y_mm inválido ({item['y_mm']!r})."
                )

        nome = str(item.get("nome") or caminho.stem).strip() or caminho.stem

        plano.novas.append(
            {
                "caminho": caminho,
                "cam_ref": cam_ref,
                "substitui": substitui,
                "x_mm": x_mm,
                "y_mm": y_mm,
                "nome": nome,
            }
        )
        if substitui:
            nome_antiga = orig_pecas[substitui][1].get("nome", substitui)
            plano.mudancas.append(
                f"Substituir desenho de '{nome_antiga}' por '{caminho.name}'"
            )
        else:
            plano.mudancas.append(f"Adicionar desenho '{nome}'")


# ---------------------------------------------------------------------------
# Aplicação em uma única transação com desfazer (Ctrl+Z)
# ---------------------------------------------------------------------------


def _resolver_layer(
    ref: str | None,
    novas_camadas: dict[str, Layer],
    editor: Any,
) -> Layer:
    if ref is not None:
        if ref in novas_camadas:
            return novas_camadas[ref]
        for layer in editor.doc.layers:
            if layer.uid == ref:
                return layer
    return editor.doc.active_layer


def _encontrar_step(doc: Any, step_uid: str) -> Step | None:
    for layer in doc.layers:
        if layer.workflow:
            for step in layer.workflow.steps:
                if step.uid == step_uid:
                    return step
    return None


def _encontrar_wp(doc: Any, wp_uid: str) -> WorkPiece | None:
    for layer in doc.layers:
        for wp in layer.all_workpieces:
            if wp.uid == wp_uid:
                return wp
    return None


def _calcular_nova_matriz_wp(wp: WorkPiece, campos: dict[str, float]) -> Matrix:
    """Calcula a nova matriz local da peça sem mutar wp nem disparar sinais."""
    local_m = wp.matrix.copy()
    world_m = wp.get_world_transform()
    if wp.parent is not None:
        try:
            parent_inv = wp.parent.get_world_transform().invert()
        except Exception:
            return local_m
    else:
        parent_inv = Matrix.identity()

    if "largura_mm" in campos or "altura_mm" in campos:
        current_w, current_h = world_m.get_abs_scale()
        nova_w = max(abs(campos.get("largura_mm", current_w)), 1e-9)
        nova_h = max(abs(campos.get("altura_mm", current_h)), 1e-9)
        if abs(nova_w - current_w) >= 1e-9 or abs(nova_h - current_h) >= 1e-9:
            _, _, angle, sx, sy, skew = world_m.decompose()
            new_sx = nova_w * (1 if sx >= 0 else -1)
            new_sy = nova_h * (1 if sy >= 0 else -1)
            uncorr = Matrix.compose(0, 0, angle, new_sx, new_sy, skew)
            anchor = wp.anchor_point
            a_old = world_m.transform_point(anchor)
            a_new = uncorr.transform_point(anchor)
            world_m = uncorr.set_translation(
                a_old[0] - a_new[0], a_old[1] - a_new[1]
            )
            local_m = parent_inv @ world_m

    if "angulo_graus" in campos:
        current_angle = local_m.get_rotation()
        delta_angle = campos["angulo_graus"] - current_angle
        if abs(delta_angle - round(delta_angle / 360.0) * 360.0) >= 1e-9:
            center_world = world_m.transform_point((0.5, 0.5))
            world_m = Matrix.rotation(delta_angle, center=center_world) @ world_m
            local_m = parent_inv @ world_m

    if "x_mm" in campos or "y_mm" in campos:
        cur_x, cur_y = world_m.transform_point((0.0, 0.0))
        dx = campos.get("x_mm", cur_x) - cur_x
        dy = campos.get("y_mm", cur_y) - cur_y
        if abs(dx) >= 1e-9 or abs(dy) >= 1e-9:
            world_m = Matrix.translation(dx, dy) @ world_m
            local_m = parent_inv @ world_m

    return local_m


def _executar_transacao(
    editor: Any,
    plano: Plano,
    importados: list[tuple[dict[str, Any], Any]],
) -> tuple[str | None, Any | None]:
    """Aplica todas as operações e SVGs já importados em UMA transação."""
    doc = editor.doc
    hm = editor.history_manager
    novas_camadas: dict[str, Layer] = {}
    cores_usadas = {
        (normalize_color(l.color) or l.color) for l in doc.layers if l.color
    }

    topo_antes = hm.undo_stack[-1] if hm.undo_stack else None
    tam_antes = len(hm.undo_stack)
    try:
        with hm.transaction("Assistente de IA") as t:
            # 1. Criar novas camadas.
            for op in plano.ops:
                if op["acao"] != "criar_camada":
                    continue
                layer = Layer(op["nome"])
                layer.visible = op["visivel"]
                cor = op["cor"] or pick_unused_color(cores_usadas)
                layer.color = cor
                cores_usadas.add(cor)
                novas_camadas[op["ref"]] = layer
                t.execute(
                    ListItemCommand(
                        owner_obj=doc,
                        item=layer,
                        undo_command="remove_layer",
                        redo_command="add_layer",
                        name="Criar camada",
                    )
                )

            # 2. Editar camadas existentes.
            for op in plano.ops:
                if op["acao"] != "editar_camada":
                    continue
                layer = next(
                    (l for l in doc.layers if l.uid == op["layer_uid"]),
                    None,
                )
                if layer is None:
                    continue
                campo = op["campo"]
                valor = op["valor"]
                if campo == "nome":
                    t.execute(
                        ChangePropertyCommand(
                            target=layer,
                            property_name="name",
                            new_value=valor,
                            setter_method_name="set_name",
                            name="Renomear camada",
                            coalesce=False,
                        )
                    )
                elif campo == "visivel":
                    t.execute(
                        ChangePropertyCommand(
                            target=layer,
                            property_name="visible",
                            new_value=valor,
                            setter_method_name="set_visible",
                            name="Visibilidade da camada",
                            coalesce=False,
                        )
                    )
                elif campo == "cor":
                    t.execute(
                        ChangePropertyCommand(
                            target=layer,
                            property_name="color",
                            new_value=valor,
                            setter_method_name="set_color",
                            name="Cor da camada",
                            coalesce=False,
                        )
                    )

            # 3. Criar novas operações.
            for op in plano.ops:
                if op["acao"] != "criar_operacao":
                    continue
                layer = _resolver_layer(op["cam_ref"], novas_camadas, editor)
                if not layer.workflow:
                    plano.recusadas.append(
                        f"Camada '{layer.name}' não possui fluxo de trabalho."
                    )
                    continue
                step_cls = step_registry.get(op["tipo"])
                if step_cls is None:
                    plano.recusadas.append(
                        f"Tipo de operação '{op['tipo']}' não está disponível."
                    )
                    continue
                try:
                    step = step_cls.create(editor.context)
                except Exception as e:
                    plano.recusadas.append(
                        f"Não foi possível criar '{op['tipo']}': {e}"
                    )
                    continue

                p = op["params"]
                if "nome" in p:
                    step.set_name(p["nome"])
                if "ativa" in p:
                    step.set_visible(p["ativa"])
                if "velocidade_corte" in p:
                    step.set_cut_speed(p["velocidade_corte"])
                if "velocidade_deslocamento" in p:
                    step.set_travel_speed(p["velocidade_deslocamento"])
                if "potencia_pct" in p and hasattr(step, "set_power"):
                    step.set_power(p["potencia_pct"] / 100.0)
                if "ar" in p and hasattr(step, "set_air_assist"):
                    step.set_air_assist(p["ar"])
                if "passadas" in p:
                    mp = _multipass_dict(step)
                    if mp is not None:
                        mp["passes"] = p["passadas"]
                        if p["passadas"] > 1:
                            mp["enabled"] = True

                t.execute(
                    ListItemCommand(
                        owner_obj=layer.workflow,
                        item=step,
                        undo_command="remove_step",
                        redo_command="add_step",
                        name="Criar operação",
                    )
                )

            # 4. Editar operações existentes.
            for op in plano.ops:
                if op["acao"] != "editar_operacao":
                    continue
                step = _encontrar_step(doc, op["step_uid"])
                if step is None:
                    continue
                for campo, valor in op["campos"].items():
                    if campo == "nome":
                        t.execute(
                            ChangePropertyCommand(
                                target=step,
                                property_name="name",
                                new_value=valor,
                                setter_method_name="set_name",
                                name="Renomear operação",
                                coalesce=False,
                            )
                        )
                    elif campo == "ativa":
                        t.execute(
                            ChangePropertyCommand(
                                target=step,
                                property_name="visible",
                                new_value=valor,
                                setter_method_name="set_visible",
                                name="Ativar/desativar operação",
                                coalesce=False,
                            )
                        )
                    elif campo == "velocidade_corte":
                        t.execute(
                            ChangePropertyCommand(
                                target=step,
                                property_name="cut_speed",
                                new_value=valor,
                                setter_method_name="set_cut_speed",
                                name="Velocidade de corte",
                                coalesce=False,
                            )
                        )
                    elif campo == "velocidade_deslocamento":
                        t.execute(
                            ChangePropertyCommand(
                                target=step,
                                property_name="travel_speed",
                                new_value=valor,
                                setter_method_name="set_travel_speed",
                                name="Velocidade de deslocamento",
                                coalesce=False,
                            )
                        )
                    elif campo == "potencia_pct" and hasattr(step, "set_power"):
                        t.execute(
                            ChangePropertyCommand(
                                target=step,
                                property_name="power",
                                new_value=valor / 100.0,
                                setter_method_name="set_power",
                                name="Potência",
                                coalesce=False,
                            )
                        )
                    elif campo == "ar" and hasattr(step, "set_air_assist"):
                        t.execute(
                            ChangePropertyCommand(
                                target=step,
                                property_name="air_assist",
                                new_value=valor,
                                setter_method_name="set_air_assist",
                                name="Assistência de ar",
                                coalesce=False,
                            )
                        )
                    elif campo == "passadas":
                        mp = _multipass_dict(step)
                        if mp is None:
                            continue

                        def _notificar(s: Step = step) -> None:
                            s.per_step_transformer_changed.send(s)
                            s.updated.send(s)

                        t.execute(
                            DictItemCommand(
                                target_dict=mp,
                                key="passes",
                                new_value=valor,
                                name="Passadas",
                                on_change_callback=_notificar,
                            )
                        )
                        if valor > 1 and not mp.get("enabled", True):
                            t.execute(
                                DictItemCommand(
                                    target_dict=mp,
                                    key="enabled",
                                    new_value=True,
                                    name="Ativar múltiplas passadas",
                                    on_change_callback=_notificar,
                                )
                            )

            # 5. Mover, renomear e transformar peças.
            for op in plano.ops:
                acao = op["acao"]
                if acao == "mover_peca":
                    wp = _encontrar_wp(doc, op["wp_uid"])
                    if wp is None or wp.parent is None:
                        continue
                    destino = _resolver_layer(op["cam_ref"], novas_camadas, editor)
                    origem = wp.parent
                    if origem is destino:
                        continue
                    old_m = wp.matrix.copy()
                    world_m = wp.get_world_transform()
                    origem_world = origem.get_world_transform()
                    destino_world = destino.get_world_transform()
                    nova_m: Matrix | None = None
                    if not isinstance(origem, Layer) or not origem_world.is_close(
                        destino_world
                    ):
                        nova_m = destino_world.invert() @ world_m
                    t.execute(
                        ListItemCommand(
                            owner_obj=origem,
                            item=wp,
                            undo_command="add_child",
                            redo_command="remove_child",
                            name="Mover peça (origem)",
                        )
                    )
                    t.execute(
                        ListItemCommand(
                            owner_obj=destino,
                            item=wp,
                            undo_command="remove_child",
                            redo_command="add_child",
                            name="Mover peça (destino)",
                        )
                    )
                    if nova_m is not None and not old_m.is_close(nova_m):
                        t.execute(
                            ChangePropertyCommand(
                                target=wp,
                                property_name="matrix",
                                new_value=nova_m,
                                old_value=old_m,
                                name="Preservar posição ao mover peça",
                                coalesce=False,
                            )
                        )
                elif acao == "renomear_peca":
                    wp = _encontrar_wp(doc, op["wp_uid"])
                    if wp is None:
                        continue
                    t.execute(
                        ChangePropertyCommand(
                            target=wp,
                            property_name="name",
                            new_value=op["valor"],
                            name="Renomear peça",
                            coalesce=False,
                        )
                    )
                elif acao == "transformar_peca":
                    wp = _encontrar_wp(doc, op["wp_uid"])
                    if wp is None:
                        continue
                    old_m = wp.matrix.copy()
                    new_m = _calcular_nova_matriz_wp(wp, op["campos"])
                    if not old_m.is_close(new_m):
                        t.execute(
                            ChangePropertyCommand(
                                target=wp,
                                property_name="matrix",
                                new_value=new_m,
                                old_value=old_m,
                                name="Transformar peça",
                                coalesce=False,
                            )
                        )

            # 6. Inserir SVGs novos (e substituir peças se solicitado).
            for spec, payload in importados:
                itens_raw = list(getattr(payload, "items", []) or [])
                itens: list[Any] = []
                for it in itens_raw:
                    if isinstance(it, Layer):
                        itens.extend(it.get_content_items())
                    else:
                        itens.append(it)
                if not itens:
                    plano.recusadas.append(
                        f"Desenho '{spec['caminho'].name}': nenhum item importado."
                    )
                    continue

                antiga: WorkPiece | None = None
                destino_layer: Layer
                alvo_x = spec["x_mm"]
                alvo_y = spec["y_mm"]

                if spec["substitui"]:
                    antiga = _encontrar_wp(doc, spec["substitui"])
                    if antiga is not None:
                        antiga_x, antiga_y = antiga.pos
                        if alvo_x is None:
                            alvo_x = antiga_x
                        if alvo_y is None:
                            alvo_y = antiga_y
                        destino_layer = (
                            _resolver_layer(spec["cam_ref"], novas_camadas, editor)
                            if spec["cam_ref"]
                            else (antiga.layer or doc.active_layer)
                        )
                    else:
                        destino_layer = _resolver_layer(
                            spec["cam_ref"], novas_camadas, editor
                        )
                else:
                    destino_layer = _resolver_layer(
                        spec["cam_ref"], novas_camadas, editor
                    )

                # Posiciona o grupo importado no canto inferior esquerdo pedido.
                if alvo_x is not None or alvo_y is not None:
                    min_x = min(it.pos[0] for it in itens)
                    min_y = min(it.pos[1] for it in itens)
                    dx = (alvo_x - min_x) if alvo_x is not None else 0.0
                    dy = (alvo_y - min_y) if alvo_y is not None else 0.0
                    if abs(dx) > 1e-6 or abs(dy) > 1e-6:
                        delta = Matrix.translation(dx, dy)
                        for it in itens:
                            it.matrix = delta @ it.matrix

                # Nome da peça importada.
                if len(itens) == 1 and spec["nome"]:
                    itens[0].name = spec["nome"]

                # Assets de origem entram na mesma transação para Ctrl+Z limpo.
                source = getattr(payload, "source", None)
                if source is not None:
                    t.execute(
                        ListItemCommand(
                            owner_obj=doc,
                            item=source,
                            undo_command="remove_asset",
                            redo_command="add_asset",
                            name="Adicionar origem do desenho",
                        )
                    )
                for asset in getattr(payload, "assets", None) or []:
                    t.execute(
                        ListItemCommand(
                            owner_obj=doc,
                            item=asset,
                            undo_command="remove_asset",
                            redo_command="add_asset",
                            name="Adicionar recurso do desenho",
                        )
                    )

                for it in itens:
                    t.execute(
                        ListItemCommand(
                            owner_obj=destino_layer,
                            item=it,
                            undo_command="remove_child",
                            redo_command="add_child",
                            name="Adicionar desenho",
                        )
                    )

                if antiga is not None and antiga.parent is not None:
                    t.execute(
                        ListItemCommand(
                            owner_obj=antiga.parent,
                            item=antiga,
                            undo_command="add_child",
                            redo_command="remove_child",
                            name="Remover peça substituída",
                        )
                    )

            # 7. Remoções (peças, operações, camadas).
            for op in plano.ops:
                if op["acao"] == "remover_peca":
                    wp = _encontrar_wp(doc, op["wp_uid"])
                    if wp is None or wp.parent is None:
                        continue
                    t.execute(
                        ListItemCommand(
                            owner_obj=wp.parent,
                            item=wp,
                            undo_command="add_child",
                            redo_command="remove_child",
                            name="Remover peça",
                        )
                    )
                elif op["acao"] == "remover_operacao":
                    step = _encontrar_step(doc, op["step_uid"])
                    if step is None or step.workflow is None:
                        continue
                    t.execute(
                        ListItemCommand(
                            owner_obj=step.workflow,
                            item=step,
                            undo_command="add_step",
                            redo_command="remove_step",
                            name="Remover operação",
                        )
                    )

            camadas_a_remover = {
                op["layer_uid"]
                for op in plano.ops
                if op["acao"] == "remover_camada"
            }
            if camadas_a_remover:
                restantes = [
                    l for l in doc.layers if l.uid not in camadas_a_remover
                ]
                if restantes:
                    t.execute(
                        ReorderListCommand(
                            target_obj=doc,
                            list_property_name="layers",
                            new_list=restantes,
                            setter_method_name="set_layers",
                            name="Remover camada",
                        )
                    )

        comando = (
            hm.undo_stack[-1]
            if hm.undo_stack
            and (
                len(hm.undo_stack) != tam_antes
                or hm.undo_stack[-1] is not topo_antes
            )
            else None
        )
        return None, comando
    except Exception as e:
        logger.exception("Erro ao aplicar plano da IA")
        return f"Erro ao aplicar alterações: {e}", None


def aplicar(
    editor: Any,
    plano: Plano,
    ao_terminar: Callable[[str | None, Any | None], None],
) -> None:
    """Aplica o plano em uma transação com Ctrl+Z; importa SVGs antes em segundo plano."""
    if plano.erro:
        ao_terminar(plano.erro, None)
        return
    if plano.vazio:
        ao_terminar(None, None)
        return

    if not plano.novas:
        erro, cmd = _executar_transacao(editor, plano, [])
        ao_terminar(erro, cmd)
        return

    doc_inicial = editor.doc

    async def _importar_e_aplicar(ctx: Any) -> None:
        importados: list[tuple[dict[str, Any], Any]] = []
        falhas: list[str] = []

        for spec in plano.novas:
            caminho: Path = spec["caminho"]
            try:
                resultado = await editor.file._load_file_async(
                    caminho, "image/svg+xml", PassthroughSpec()
                )
                if not resultado or not resultado.payload or not resultado.payload.items:
                    falhas.append(
                        f"Desenho '{caminho.name}': o importador não gerou peças."
                    )
                    continue
                importados.append((spec, resultado.payload))
            except Exception as e:
                logger.exception("Falha ao importar SVG %s", caminho)
                falhas.append(f"Desenho '{caminho.name}': falha ao importar ({e}).")

        def _no_fio_principal() -> None:
            if editor.doc is not doc_inicial:
                ao_terminar(
                    "Projeto trocado durante a importação; alterações descartadas.",
                    None,
                )
                return
            plano.recusadas.extend(falhas)
            if not plano.ops and not importados:
                ao_terminar(None, None)
                return
            erro, cmd = _executar_transacao(editor, plano, importados)
            ao_terminar(erro, cmd)

        editor.task_manager.schedule_on_main_thread(_no_fio_principal)

    editor.task_manager.add_coroutine(
        _importar_e_aplicar,
        key=f"laser-ia-import-{uuid.uuid4().hex}",
    )
