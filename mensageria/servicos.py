"""Conectar e desconectar o WhatsApp de uma loja, com registro na auditoria."""
from django.db import transaction

from auditoria.models import registrar_evento
from config.base import RegraVioladaError
from empresas.models import Contador
from empresas.servicos import exigir_escrita
from mensageria import baileys


def _registrar(membro, acao, origem):
    with transaction.atomic():
        registrar_evento(Contador.travar(membro.empresa), acao, membro.empresa, membro, {}, origem)


def _conferir(e):
    if e["estado"] == "desligado":
        raise RegraVioladaError("O serviço de WhatsApp está desligado.")


def conectar(membro, origem=None):
    exigir_escrita(membro.empresa)
    _conferir(baileys.conectar(membro.empresa))
    _registrar(membro, "CONEXAO_WHATSAPP_PEDIDA", origem)


def desconectar(membro, origem=None):
    _conferir(baileys.desconectar(membro.empresa))
    _registrar(membro, "WHATSAPP_DESCONECTADO", origem)
