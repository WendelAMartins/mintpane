#!/usr/bin/env python3
"""Base leve de internacionalização (PT-BR padrão + EN) sem dependências externas."""
import os

_EN = {
    "Opções do computador": "Computer options",
    "Escolha o que deseja fazer": "Choose what you want to do",
    "Gerenciador de Tarefas": "Task Manager",
    "Mostra e encerra programas abertos (Ctrl+Shift+Esc)": "View and close running programs (Ctrl+Shift+Esc)",
    "Desligar": "Shut down",
    "Fecha todos os programas e desliga o PC": "Close all programs and turn off the PC",
    "Desligar o computador? Todos os programas abertos serão fechados.": "Shut down the computer? All open programs will be closed.",
    "Reiniciar": "Restart",
    "Reinicia o computador agora": "Restart the computer now",
    "Reiniciar o computador? Todos os programas abertos serão fechados.": "Restart the computer? All open programs will be closed.",
    "Suspender": "Sleep",
    "Mantém a sessão aberta em baixo consumo": "Keep your session open in low-power mode",
    "Bloquear tela": "Lock screen",
    "Protege sua sessão com a senha": "Protect your session with your password",
    "Sair da sessão": "Sign out",
    "Encerra sua sessão atual do usuário": "End your current user session",
    "Sair da sessão atual? Alterações não salvas podem ser perdidas.": "Sign out of the current session? Unsaved changes may be lost.",
    "Cancelar": "Cancel",
    "Energia": "Power",
    "Configurações": "Settings",
    "Sistema": "System",
    "Bluetooth e dispositivos": "Bluetooth & devices",
    "Rede e internet": "Network & internet",
    "Personalização": "Personalization",
    "Aplicativos": "Apps",
    "Contas": "Accounts",
    "Hora e idioma": "Time & language",
    "Acessibilidade": "Accessibility",
    "Atualização": "Updates",
    "Sobre": "About",
}


def detectar_idioma():
    """Retorna 'en' quando o ambiente pede inglês; caso contrário 'pt_BR'."""
    for var in ("WIN11_LANG", "LC_ALL", "LC_MESSAGES", "LANG"):
        val = (os.environ.get(var) or "").strip().lower()
        if not val or val in ("c", "posix"):
            continue
        if val.startswith("pt"):
            return "pt_BR"
        if val.startswith("en"):
            return "en"
    return "pt_BR"


def t(texto, lang=None):
    """Traduz texto em PT-BR para o idioma ativo (fallback: texto original)."""
    idioma = lang or detectar_idioma()
    if idioma == "en":
        return _EN.get(texto, texto)
    return texto
