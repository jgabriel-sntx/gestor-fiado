"""Envio de WhatsApp.

O resto do sistema só conhece `enviar(empresa, telefone, conteudo)`. Trocar o fornecedor é
trocar `MENSAGERIA_BACKEND` no .env:

    mensageria.teste.MensageiroTeste       desenvolvimento, não envia nada
    mensageria.baileys.MensageiroBaileys   não oficial, para validar; QR code na tela
    mensageria.oficial.MensageiroOficial   API da Meta, pronta para quando trocar

Código de confirmação sai na hora. O resto passa pela fila (mensageria/fila.py).
"""
from django.conf import settings
from django.utils.module_loading import import_string


# Os números dos clientes fictícios podem ser de alguém de verdade: nunca recebem nada.
NUMEROS_DA_DEMO = ("558890000000", "5588988887777")


class EnvioFalhouError(Exception):
    """`temporario`: nada foi enviado e vale tentar de novo mais tarde."""

    def __init__(self, mensagem, *, temporario=False):
        super().__init__(mensagem)
        self.temporario = temporario


def em_teste():
    """Verdadeiro quando a mensagem não sai do computador. Nunca em produção."""
    return settings.DEBUG and settings.MENSAGERIA_BACKEND.startswith("mensageria.teste.")


def usa_baileys():
    return settings.MENSAGERIA_BACKEND.startswith("mensageria.baileys.")


def usa_oficial():
    return settings.MENSAGERIA_BACKEND.startswith("mensageria.oficial.")


def enviar(empresa, telefone, conteudo):
    """Devolve o código da mensagem no fornecedor, se houver. Levanta EnvioFalhouError."""
    if not settings.MENSAGERIA_BACKEND:
        raise EnvioFalhouError("O envio por WhatsApp ainda não foi configurado.")
    if not settings.MENSAGERIA_BACKEND.startswith("mensageria.teste."):
        if telefone.startswith(NUMEROS_DA_DEMO):
            raise EnvioFalhouError("Cliente de demonstração: o número é fictício.")
        if settings.WHATSAPP_SO_PARA and telefone not in settings.WHATSAPP_SO_PARA:
            raise EnvioFalhouError("Este número não está em WHATSAPP_SO_PARA.")
    fornecedor = import_string(settings.MENSAGERIA_BACKEND)()
    return fornecedor.enviar(empresa, telefone, conteudo) or ""
