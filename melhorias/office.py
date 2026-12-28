#!/usr/bin/env python3
"""
Configura o LibreOffice para visual em faixa de opções (notebookbar.ui),
formatos padrão compatíveis com Office 2007+ (.docx/.xlsx/.pptx) e sem
aviso de formato não nativo.

Uso:
  python3 office.py            # aplica ajustes (salva estado anterior)
  python3 office.py --desfazer # remove apenas os itens que ainda têm o nosso valor
"""
import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

XCU_PATH = os.path.expanduser("~/.config/libreoffice/4/user/registrymodifications.xcu")
STATE_DIR = os.path.expanduser("~/.local/share/win11-melhorias")
STATE_PATH = os.path.join(STATE_DIR, "office-estado.json")

NS_OOR = "http://openoffice.org/2001/registry"
NS_XS = "http://www.w3.org/2001/XMLSchema"
NS_XSI = "http://www.w3.org/2001/XMLSchema-instance"

ET.register_namespace("oor", NS_OOR)
ET.register_namespace("xs", NS_XS)
ET.register_namespace("xsi", NS_XSI)

OOR_PATH = f"{{{NS_OOR}}}path"
OOR_NAME = f"{{{NS_OOR}}}name"
OOR_OP = f"{{{NS_OOR}}}op"
OOR_TYPE = f"{{{NS_OOR}}}type"

# Cada tupla: (oor:path, oor:name, valor, oor:type)
ITENS_DESEJADOS = [
    (
        "/org.openoffice.Setup/Office/Factories/org.openoffice.Setup:Factory['com.sun.star.text.TextDocument']",
        "ooSetupFactoryDefaultFilter",
        "MS Word 2007 XML",
        None,
    ),
    (
        "/org.openoffice.Setup/Office/Factories/org.openoffice.Setup:Factory['com.sun.star.sheet.SpreadsheetDocument']",
        "ooSetupFactoryDefaultFilter",
        "Calc MS Excel 2007 XML",
        None,
    ),
    (
        "/org.openoffice.Setup/Office/Factories/org.openoffice.Setup:Factory['com.sun.star.presentation.PresentationDocument']",
        "ooSetupFactoryDefaultFilter",
        "Impress MS PowerPoint 2007 XML",
        None,
    ),
    (
        "/org.openoffice.Office.Common/Save/Document",
        "WarnAlienFormat",
        "false",
        None,
    ),
    # Sem "Dica do dia" nem aviso de novidades ao abrir
    ("/org.openoffice.Office.Common/Misc", "ShowTipOfTheDay", "false", None),
    ("/org.openoffice.Office.UI.Infobar/Enabled", "WhatsNew", "false", None),
    (
        "/org.openoffice.Office.UI.ToolbarMode",
        "ActiveWriter",
        "notebookbar.ui",
        None,
    ),
    (
        "/org.openoffice.Office.UI.ToolbarMode",
        "ActiveCalc",
        "notebookbar.ui",
        None,
    ),
    (
        "/org.openoffice.Office.UI.ToolbarMode",
        "ActiveImpress",
        "notebookbar.ui",
        None,
    ),
    (
        "/org.openoffice.Office.UI.ToolbarMode/Applications/org.openoffice.Office.UI.ToolbarMode:Application['Writer']",
        "Active",
        "notebookbar.ui",
        None,
    ),
    (
        "/org.openoffice.Office.UI.ToolbarMode/Applications/org.openoffice.Office.UI.ToolbarMode:Application['Calc']",
        "Active",
        "notebookbar.ui",
        None,
    ),
    (
        "/org.openoffice.Office.UI.ToolbarMode/Applications/org.openoffice.Office.UI.ToolbarMode:Application['Impress']",
        "Active",
        "notebookbar.ui",
        None,
    ),
]


def _libreoffice_aberto():
    """Verifica se soffice.bin do usuário atual está em execução (sem shell)."""
    meu_uid = os.getuid()
    try:
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            proc_dir = os.path.join("/proc", pid)
            try:
                if os.stat(proc_dir).st_uid != meu_uid:
                    continue
                with open(os.path.join(proc_dir, "comm"), "r", encoding="utf-8", errors="ignore") as f:
                    if f.read().strip() == "soffice.bin":
                        return True
            except OSError:
                continue
        return False
    except OSError:
        pass
    try:
        r = subprocess.run(
            ["pgrep", "-u", str(meu_uid), "-x", "soffice.bin"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            shell=False,
        )
        return r.returncode == 0
    except OSError:
        return False


def _item_key(path, name):
    return f"{path}::{name}"


def _criar_arvore_vazia():
    root = ET.Element(f"{{{NS_OOR}}}items")
    return ET.ElementTree(root)


def _carregar_xcu(xcu_path):
    if not os.path.isfile(xcu_path):
        return _criar_arvore_vazia(), False
    try:
        tree = ET.parse(xcu_path)
    except ET.ParseError as exc:
        raise RuntimeError(f"Arquivo XML inválido em {xcu_path}: {exc}") from exc
    root = tree.getroot()
    if not root.tag.endswith("items"):
        raise RuntimeError(f"Estrutura inesperada em {xcu_path}: tag raiz '{root.tag}'.")
    return tree, True


def _fazer_backup(xcu_path):
    if not os.path.isfile(xcu_path):
        return None
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    bak_path = f"{xcu_path}.bak-win11-{ts}"
    shutil.copy2(xcu_path, bak_path)
    return bak_path


def _serializar(root):
    """O ElementTree so declara prefixos usados em tags/atributos; o LibreOffice
    usa xs: dentro de VALORES (oor:type="xs:string"), entao declaramos os tres."""
    corpo = ET.tostring(root, encoding="unicode")
    fim = corpo.index(">")
    if corpo[fim - 1] == "/":
        fim -= 1
    faltam = "".join(
        f' xmlns:{p}="{uri}"'
        for p, uri in (("oor", NS_OOR), ("xs", NS_XS), ("xsi", NS_XSI))
        if f"xmlns:{p}=" not in corpo[:fim]
    )
    texto = '<?xml version="1.0" encoding="UTF-8"?>\n' + corpo[:fim] + faltam + corpo[fim:]
    ET.fromstring(texto.encode("utf-8"))  # confere antes de gravar
    return texto.encode("utf-8")


def _escrever_atomico(xcu_path, tree):
    parent = os.path.dirname(xcu_path)
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".regmod-", suffix=".xcu.tmp", dir=parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(_serializar(tree.getroot()))
        os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, xcu_path)
    except Exception:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise


def _salvar_json_atomico(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".estado-", suffix=".json.tmp", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, path)
    except Exception:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise


def _encontrar_item(root, path, name):
    for item in list(root):
        if not item.tag.endswith("item"):
            continue
        if item.attrib.get(OOR_PATH) != path:
            continue
        prop = None
        for ch in item:
            if ch.tag.endswith("prop") and ch.attrib.get(OOR_NAME) == name:
                prop = ch
                break
        if prop is not None:
            return item, prop
    return None, None


def _ler_valor_prop(prop):
    for ch in prop:
        if ch.tag.endswith("value"):
            return "" if ch.text is None else ch.text
    return None


def _definir_item(root, path, name, valor, oor_type=None, op="fuse"):
    item, prop = _encontrar_item(root, path, name)
    if prop is not None:
        if op:
            prop.attrib[OOR_OP] = op
        elif OOR_OP in prop.attrib:
            del prop.attrib[OOR_OP]
        val_el = None
        for ch in prop:
            if ch.tag.endswith("value"):
                val_el = ch
                break
        if val_el is None:
            val_el = ET.SubElement(prop, "value")
        val_el.text = str(valor)
        if oor_type:
            prop.attrib[OOR_TYPE] = oor_type
        return

    item = ET.SubElement(root, "item", {OOR_PATH: path})
    attrs = {OOR_NAME: name}
    if op:
        attrs[OOR_OP] = op
    if oor_type:
        attrs[OOR_TYPE] = oor_type
    prop = ET.SubElement(item, "prop", attrs)
    val_el = ET.SubElement(prop, "value")
    val_el.text = str(valor)


def _remover_item(root, path, name):
    item, prop = _encontrar_item(root, path, name)
    if item is not None:
        item.remove(prop)
        if len(item) == 0:
            root.remove(item)
        return True
    return False


def aplicar():
    if _libreoffice_aberto():
        print("Erro: o LibreOffice está aberto (soffice.bin). Feche-o antes de aplicar os ajustes.", file=sys.stderr)
        return 1

    tree, existia = _carregar_xcu(XCU_PATH)
    root = tree.getroot()

    bak = _fazer_backup(XCU_PATH)
    if bak:
        print(f"Cópia de segurança salva em: {bak}")

    # Preserva o estado anterior já salvo (execução repetida é idempotente)
    estado = {"xcu_existia": existia, "itens": {}}
    if os.path.isfile(STATE_PATH):
        try:
            with open(STATE_PATH, "r", encoding="utf-8") as fh:
                salvo = json.load(fh)
            if isinstance(salvo, dict) and isinstance(salvo.get("itens"), dict):
                estado = salvo
        except (OSError, ValueError):
            pass

    for path, name, valor, oor_type in ITENS_DESEJADOS:
        key = _item_key(path, name)
        item, prop = _encontrar_item(root, path, name)
        if key not in estado["itens"]:
            if prop is not None:
                estado["itens"][key] = {
                    "path": path,
                    "name": name,
                    "existed": True,
                    "old_value": _ler_valor_prop(prop),
                    "old_op": prop.attrib.get(OOR_OP),
                    "old_type": prop.attrib.get(OOR_TYPE),
                    "our_value": valor,
                }
            else:
                estado["itens"][key] = {
                    "path": path,
                    "name": name,
                    "existed": False,
                    "old_value": None,
                    "old_op": None,
                    "old_type": None,
                    "our_value": valor,
                }
        else:
            estado["itens"][key]["our_value"] = valor

        _definir_item(root, path, name, valor, oor_type=oor_type, op="fuse")

    _salvar_json_atomico(STATE_PATH, estado)
    _escrever_atomico(XCU_PATH, tree)
    print("Ajustes do LibreOffice aplicados com sucesso.")
    return 0


def desfazer():
    if _libreoffice_aberto():
        print("Erro: o LibreOffice está aberto (soffice.bin). Feche-o antes de desfazer os ajustes.", file=sys.stderr)
        return 1

    if not os.path.isfile(STATE_PATH):
        print("Nada para desfazer: nenhum estado anterior registrado.", file=sys.stderr)
        return 1

    if not os.path.isfile(XCU_PATH):
        print("Arquivo do LibreOffice não encontrado; removendo apenas o estado salvo.")
        os.remove(STATE_PATH)
        return 0

    with open(STATE_PATH, "r", encoding="utf-8") as fh:
        estado = json.load(fh)

    tree, _ = _carregar_xcu(XCU_PATH)
    root = tree.getroot()

    bak = _fazer_backup(XCU_PATH)
    if bak:
        print(f"Cópia de segurança salva em: {bak}")

    alterados = 0
    mantidos = 0
    itens = estado.get("itens", {})
    for _key, info in itens.items():
        path = info.get("path")
        name = info.get("name")
        our_value = info.get("our_value")
        if not path or not name:
            continue
        _item, prop = _encontrar_item(root, path, name)
        if prop is None:
            continue
        cur_val = _ler_valor_prop(prop)
        if cur_val != our_value:
            # Usuário mudou depois: respeita a escolha atual
            mantidos += 1
            continue
        if info.get("existed"):
            _definir_item(
                root,
                path,
                name,
                "" if info.get("old_value") is None else info.get("old_value"),
                oor_type=info.get("old_type"),
                op=info.get("old_op") or "fuse",
            )
            alterados += 1
        else:
            if _remover_item(root, path, name):
                alterados += 1

    _escrever_atomico(XCU_PATH, tree)
    try:
        os.remove(STATE_PATH)
    except OSError:
        pass

    print(f"Desfeito: {alterados} item(ns) restaurado(s)/removido(s); {mantidos} mantido(s) por terem sido alterados.")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Ajusta padrões e faixa de opções do LibreOffice.")
    parser.add_argument("--desfazer", action="store_true", help="Desfaz apenas os itens aplicados por este script.")
    args = parser.parse_args()
    try:
        return desfazer() if args.desfazer else aplicar()
    except Exception as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
