"""Fila de envio. Quem entrega é mensageria/entrega.py."""
import datetime as dt
import threading

from django.db import transaction
from django.utils import timezone

from config.base import RegraVioladaError
from empresas.servicos import exigir_escrita, exigir_gerente
from mensageria import EnvioFalhouError, enviar
from mensageria.modelos import Conteudo
from mensageria.models import Mensagem

S = Mensagem.Situacao
VALIDADE = dt.timedelta(days=1)
# Acorda o entregador quando ele roda no mesmo processo do site.
novidade = threading.Event()


def enfileirar(cliente, tipo, conteudo, chave=None):
    """Grava junto com a operação que gerou a mensagem. Devolve None se a chave já existe."""
    transaction.on_commit(novidade.set)
    dados = dict(empresa=cliente.empresa, cliente=cliente, tipo=tipo, texto=conteudo.texto,
                 modelo=conteudo.modelo, parametros=conteudo.parametros, botao=conteudo.botao)
    if chave is None:
        return Mensagem.objects.create(**dados)
    mensagem, nova = Mensagem.objects.get_or_create(chave=chave, defaults=dados)
    return mensagem if nova else None


def _conteudo_para_envio(m):
    """Confere de novo na hora de enviar. Devolve (conteúdo, motivo para não enviar)."""
    if not m.cliente.telefone_confirmado_em:
        return None, "O WhatsApp do cliente não está confirmado."
    if m.tipo == Mensagem.Tipo.COBRANCA:
        from cobranca.servicos import impedimento, montar_cobranca
        if m.criada_em.astimezone(m.empresa.fuso).date() != m.empresa.hoje():
            return None, "A cobrança era de outro dia."
        if motivo := impedimento(m.cliente):
            return None, motivo
        conteudo = montar_cobranca(m.cliente)
        return conteudo, "" if conteudo else "Não há mais o que cobrar."
    return Conteudo(m.texto, m.modelo, m.parametros, m.botao), ""


def processar_uma():
    """Envia a próxima mensagem. Devolve a Mensagem, ou None se a fila está vazia."""
    agora = timezone.now()
    with transaction.atomic():
        m = (Mensagem.objects.select_for_update(skip_locked=True, of=["self"])
             .filter(situacao=S.PENDENTE, proxima_em__lte=agora)
             .select_related("cliente", "empresa__config").order_by("proxima_em").first())
        if m is None:
            return None
        conteudo, motivo = _conteudo_para_envio(m)
        if motivo:
            m.situacao, m.erro = S.CANCELADA, motivo
            m.save()
            return m
        # Marca antes de enviar: se o processo cair no meio, a mensagem não sai duas vezes.
        m.situacao, m.texto, m.telefone = S.ENVIANDO, conteudo.texto, m.cliente.telefone
        m.parametros, m.provedor_id = conteudo.parametros, ""
        m.tentativas += 1
        m.proxima_em = agora
        m.save()
    try:
        m.provedor_id = enviar(m.empresa, m.telefone, conteudo)
    except EnvioFalhouError as erro:
        m.erro = str(erro)[:200]
        if erro.temporario and agora - m.criada_em < VALIDADE:
            m.situacao = S.PENDENTE
            m.proxima_em = agora + dt.timedelta(minutes=min(2 ** min(m.tentativas, 6), 30))
        else:
            m.situacao = S.FALHOU
    else:
        m.situacao, m.erro, m.enviada_em = S.ENVIADA, "", timezone.now()
    m.save()
    return m


def marcar_interrompidas():
    """Mensagens cujo envio foi cortado no meio. Não repete, porque podem ter chegado."""
    return Mensagem.objects.filter(
        situacao=S.ENVIANDO, proxima_em__lt=timezone.now() - dt.timedelta(minutes=5)
    ).update(situacao=S.FALHOU, erro="Envio interrompido: a mensagem pode ter chegado.")


@transaction.atomic
def reenviar(mensagem_id, membro):
    exigir_gerente(membro)
    exigir_escrita(membro.empresa)
    m = Mensagem.objects.select_for_update().get(pk=mensagem_id, empresa=membro.empresa)
    if m.situacao != S.FALHOU or m.tipo == Mensagem.Tipo.COBRANCA:
        raise RegraVioladaError("Só dá para reenviar avisos e comprovantes que falharam.")
    m.situacao, m.proxima_em = S.PENDENTE, timezone.now()
    m.save()
    transaction.on_commit(novidade.set)
    return m
