#!/usr/bin/env python3
"""Testes unitários do módulo base de internacionalização (i18n)."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "settings-lib"))
import i18n


class TestI18n(unittest.TestCase):
    def test_padrao_pt_br(self):
        self.assertEqual(i18n.t("Desligar", lang="pt_BR"), "Desligar")

    def test_traducao_en(self):
        self.assertEqual(i18n.t("Desligar", lang="en"), "Shut down")
        self.assertEqual(i18n.t("Cancelar", lang="en"), "Cancel")
        self.assertEqual(i18n.t("Configurações", lang="en"), "Settings")

    def test_fallback_chave_desconhecida(self):
        self.assertEqual(i18n.t("Texto inexistente", lang="en"), "Texto inexistente")

    def test_deteccao_por_env(self):
        old = {k: os.environ.get(k) for k in ("WIN11_LANG", "LC_ALL", "LC_MESSAGES", "LANG")}
        try:
            for k in old:
                os.environ.pop(k, None)
            self.assertEqual(i18n.detectar_idioma(), "pt_BR")
            os.environ["LC_ALL"] = "en_US.UTF-8"
            self.assertEqual(i18n.detectar_idioma(), "en")
            os.environ["WIN11_LANG"] = "pt_BR"
            self.assertEqual(i18n.detectar_idioma(), "pt_BR")
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


if __name__ == "__main__":
    unittest.main()
