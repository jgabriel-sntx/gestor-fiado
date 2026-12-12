"""Confirmação do WhatsApp do Cliente por código de 6 números."""
import datetime as dt
import secrets

from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from auditoria.models import registrar_evento
from clientes.models import Cliente, CodigoConfirmacao
from config.base import RegraVioladaError
from empresas.models import Contador
from empresas.servicos import exigir_escrita
from mensageria import EnvioFalhouError, enviar
from mensageria.modelos import CODIGO, Conteudo

VALIDADE = dt.timedelta(minutes=10)
ESPERA = dt.timedelta(seconds=60)
MAX_TENTATIVAS = 5
MAX_POR_DIA = 5


def _resumo(cliente, telefone, codigo):
    return salted_hmac("confirmacao-whatsapp", f"{cliente.pk}:{telefone}:{codigo}",
                       algorithm="sha256").hexdigest()


def enviar_codigo(cliente, membro):
    """Envia um código novo e devolve o texto da mensagem."""
    agora = timezone.now()
    with transaction.atomic():
        exigir_escrita(membro.empresa)
        cliente = Cliente.objects.select_for_update().get(pk=cliente.pk, empresa=membro.empresa)
        if cliente.telefone_confirmado_em:
            raise RegraVioladaError("O WhatsApp deste cliente já está confirmado.")
        recentes = cliente.codigos.filter(criado_em__gt=agora - dt.timedelta(days=1))
        if recentes.filter(criado_em__gt=agora - ESPERA).exists():
            raise RegraVioladaError("Aguarde um minuto para enviar outro código.")
        if recentes.count() >= MAX_POR_DIA:
            raise RegraVioladaError("Limite de códigos por dia atingido para este cliente.")
        codigo = f"{secrets.randbelow(10**6):06d}"
        CodigoConfirmacao.objects.create(
            cliente=cliente, telefone=cliente.telefone, expira_em=agora + VALIDADE,
            resumo=_resumo(cliente, cliente.telefone, codigo))
    texto = (f"{membro.empresa.nome_fantasia}: seu código para abrir o cadastro de compras "
             f"a prazo é {codigo}. Ele vale por 10 minutos. Só informe ao atendente da loja "
             "se foi você quem pediu.")
    try:
        enviar(membro.empresa, cliente.telefone,
               Conteudo(texto, CODIGO, [codigo], botao=codigo))
    except EnvioFalhouError as erro:
        raise RegraVioladaError(str(erro)) from erro
    return texto


def confirmar_codigo(cliente, codigo, membro, origem=None):
    erro = None
    with transaction.atomic():
        exigir_escrita(membro.empresa)
        cliente = Cliente.objects.select_for_update().get(pk=cliente.pk, empresa=membro.empresa)
        atual = cliente.codigos.first()
        if (atual is None or atual.usado_em or atual.expira_em < timezone.now()
                or atual.telefone != cliente.telefone or atual.tentativas >= MAX_TENTATIVAS):
            erro = "Esse código não vale mais. Envie outro."
        elif not constant_time_compare(
                atual.resumo, _resumo(cliente, cliente.telefone, codigo.strip())):
            atual.tentativas += 1
            atual.save()
            erro = "Código incorreto."
        else:
            atual.usado_em = cliente.telefone_confirmado_em = timezone.now()
            atual.save()
            cliente.save()
            registrar_evento(Contador.travar(membro.empresa), "WHATSAPP_CONFIRMADO", cliente,
                             membro, {"telefone": cliente.telefone}, origem)
    # Fora da transação, para a tentativa errada continuar contada.
    if erro:
        raise RegraVioladaError(erro)
    return cliente
