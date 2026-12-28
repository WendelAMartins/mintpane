#!/usr/bin/env python3
"""Testes unitários puros (sem X11/GTK) para lógica de apoio e regras do CONTRIBUTING.md."""
import ast
import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_module(name: str, rel_path: str):
    path = os.path.join(ROOT, rel_path)
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class TestNumlock(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load_module("win11_numlock_test", "melhorias/win11-numlock")

    def test_tem_bit_basico(self):
        # Bit 0 e bit 4 ativos no word menos significativo
        self.assertTrue(self.mod._tem_bit("0 11", 0))
        self.assertTrue(self.mod._tem_bit("0 11", 4))
        self.assertFalse(self.mod._tem_bit("0 11", 1))
        self.assertFalse(self.mod._tem_bit("", 0))

    def test_ignora_teclado_interno_e_virtual(self):
        bloco_interno = [
            "I: Bus=0011 Vendor=0001 Product=0001 Version=ab83",
            'N: Name="AT Translated Set 2 keyboard"',
            "H: Handlers=sysrq kbd event0 leds",
            "B: KEY=402000007 ff9f207ac14057ff febeffdfffefffff fffffffffffffffe",
        ]
        self.assertFalse(self.mod._dispositivo_e_teclado_externo_com_numpad(bloco_interno))

    def test_detecta_usb_com_numpad(self):
        # Liga todos os bits de KP_DIGITS (71..73, 75..77, 79..81)
        word_len = self.mod.BITS_PER_LONG
        words = [0, 0]
        for kc in self.mod.KP_DIGITS:
            words[kc // word_len] |= 1 << (kc % word_len)
        key_line = " ".join(f"{w:x}" for w in reversed(words))
        bloco_usb = [
            "I: Bus=0003 Vendor=046d Product=c31c Version=0110",
            'N: Name="Logitech USB Keyboard"',
            "H: Handlers=sysrq kbd event4 leds",
            f"B: KEY={key_line}",
        ]
        self.assertTrue(self.mod._dispositivo_e_teclado_externo_com_numpad(bloco_usb))


class TestProgramasWindows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, os.path.join(ROOT, "winapps"))
        cls.mod = _load_module("programas_windows_test", "winapps/programas_windows.py")

    def test_prefixo_inexistente_retorna_lista_vazia(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.mod.listar(tmp), [])

    def test_le_chave_uninstall_sem_wine(self):
        reg = (
            "WINE REGISTRY Version 2\n"
            "[Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Uninstall\\\\AppTeste] 1700000000\n"
            '"DisplayName"="Editor Exemplo"\n'
            '"DisplayVersion"="1.2.3"\n'
            '"Publisher"="Empresa Livre"\n'
            '"UninstallString"="C:\\\\Program Files\\\\Editor\\\\unins000.exe"\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "system.reg"), "w", encoding="utf-8") as fh:
                fh.write(reg)
            itens = self.mod.listar(tmp)
            self.assertEqual(len(itens), 1)
            self.assertEqual(itens[0]["nome"], "Editor Exemplo")
            self.assertEqual(itens[0]["versao"], "1.2.3")
            self.assertEqual(itens[0]["editor"], "Empresa Livre")


class TestRegrasContribuicao(unittest.TestCase):
    def test_sem_shell_true_em_codigo_python(self):
        violacoes = []
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = [d for d in dirnames if d not in (".git", "tema", "docs", "testes")]
            for fname in sorted(filenames):
                fpath = os.path.join(dirpath, fname)
                is_py = fname.endswith(".py")
                if not is_py and "." not in fname:
                    try:
                        with open(fpath, "rb") as fh:
                            first = fh.readline(128)
                        is_py = first.startswith(b"#!") and b"python" in first.lower()
                    except OSError:
                        continue
                if not is_py:
                    continue
                with open(fpath, "r", encoding="utf-8", errors="replace") as fh:
                    tree = ast.parse(fh.read(), filename=fpath)
                for node in ast.walk(tree):
                    if isinstance(node, ast.keyword) and node.arg == "shell":
                        if isinstance(node.value, ast.Constant) and node.value.value is True:
                            violacoes.append(os.path.relpath(fpath, ROOT))
        self.assertEqual(violacoes, [], f"Uso proibido de shell=True em: {violacoes}")

    def test_sem_sudo_nos_scripts_de_usuario(self):
        scripts_usuario = [
            "instalar.sh",
            "restaurar.sh",
            "aplicar.sh",
            "barra.sh",
            "explorador.sh",
            "area-trabalho.sh",
            "winapps/instalar-winapps.sh",
            "winapps/remover-winapps.sh",
            "melhorias/instalar-melhorias.sh",
            "otimizar/otimizar-usuario.sh",
        ]
        violacoes = []
        for rel in scripts_usuario:
            path = os.path.join(ROOT, rel)
            if not os.path.isfile(path):
                continue
            with open(path, "r", encoding="utf-8") as fh:
                for lineno, line in enumerate(fh, 1):
                    s = line.strip()
                    if s.startswith("#") or s.startswith("echo "):
                        continue
                    if "sudo " in s:
                        violacoes.append(f"{rel}:{lineno}: {s}")
        self.assertEqual(violacoes, [], f"Comando sudo inesperado em script de usuário: {violacoes}")


if __name__ == "__main__":
    unittest.main()
