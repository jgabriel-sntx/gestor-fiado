"""Comprovante, Aceite e Contestação.

O financeiro não conhece este app: ele reage aos Eventos, na mesma transação.
"""
from django.conf import settings
from django.db import transaction
from django.db.models import Exists, OuterRef, Subquery

from auditoria.models import registrar_evento
from clientes.models import Cliente
from comprovacao.models import Comprovante, Replica, Resposta
from config.base import RegraVioladaError
from config.formatos import quantidade, reais
from empresas.models import Contador
from empresas.servicos import exigir_escrita, exigir_gerente
from fiados.servicos import saldo_devedor
from mensageria.fila import enfileirar
from mensageria.modelos import Conteudo, cabe, limpar
from mensageria.models import Mensagem


def endereco_publico(comprovante):
    return f"{settings.SITE_URL}/c/{comprovante.token}/"


def selo_do_fiado(fiado):
    return fiado.empresa.eventos.get(objeto_id=fiado.pk, acao="FIADO_REGISTRADO").selo


def montar_comprovante(comprovante, resposta=""):
    f = comprovante.fiado
    nome = f.cliente.nome.split()[0]
    abertura = f"a loja respondeu: {resposta}" if resposta else "seu fiado foi registrado"
    itens = list(f.itens.all())
    linhas = [f"{quantidade(i.quantidade)} {i.unidade} {i.descricao}: {reais(i.total)}"
              for i in itens[:15]] or [f.observacao]
    if len(itens) > 15:
        linhas.append(f"e mais {len(itens) - 15} itens no link")
    vence = f.parcelas.first().vencimento
    texto = "\n".join([
        f"{f.empresa}: {nome}, {abertura}.", "", *linhas, "",
        f"Total: {reais(f.total)}", f"Vence em: {vence:%d/%m/%Y}", "",
        "Confira e confirme, ou avise se algo estiver errado:", endereco_publico(comprovante)])
    if resposta:
        modelo, valores = "fiado_resposta", limpar([nome, f.empresa, reais(f.total), resposta])
    else:
        modelo = "fiado_comprovante"
        valores = limpar([nome, f.empresa, "; ".join(linhas), reais(f.total),
                          f"{vence:%d/%m/%Y}"])
        if not cabe(modelo, valores):
            valores[2] = f"{len(itens)} itens, veja no botão"
    return Conteudo(texto, modelo, valores, botao=comprovante.token)


def _enviar(comprovante, **kw):
    return enfileirar(comprovante.fiado.cliente, Mensagem.Tipo.COMPROVANTE,
                      montar_comprovante(comprovante, **kw))


def ao_registrar_evento(sender, evento, objeto, **kwargs):
    acao = evento.acao
    if acao not in ("FIADO_REGISTRADO", "FIADO_CANCELADO", "BAIXA_REGISTRADA", "BAIXA_ESTORNADA"):
        return
    comprovante = Comprovante.objects.create(fiado=objeto) if acao == "FIADO_REGISTRADO" else None
    cliente, empresa = objeto.cliente, objeto.empresa
    if not (empresa.config.enviar_comprovantes and cliente.telefone_confirmado_em):
        return
    if comprovante:
        _enviar(comprovante)
        return
    deve = reais(saldo_devedor(cliente))
    saldo = f"Você deve agora: {deve}."
    if acao == "FIADO_CANCELADO":
        tipo, frase = Mensagem.Tipo.CORRECAO, (
            f"o fiado {objeto.numero}, de {reais(objeto.total)}, foi cancelado.")
        oque, valor = f"cancelamento do fiado {objeto.numero}", objeto.total
    elif acao == "BAIXA_ESTORNADA":
        tipo, frase = Mensagem.Tipo.CORRECAO, (
            f"o lançamento de {reais(objeto.valor)} ({objeto.titulo}) foi estornado.")
        oque, valor = f"estorno do lançamento ({objeto.titulo})", objeto.valor
    else:
        tipo = Mensagem.Tipo.RECEBIMENTO
        frase = (f"recebemos {reais(objeto.valor)} ({objeto.titulo})." if objeto.forma
                 else f"abatemos {reais(objeto.valor)} da sua conta ({objeto.titulo}).")
        oque = f"{'recebimento' if objeto.forma else 'abatimento'} ({objeto.titulo})"
        valor = objeto.valor
    nome = cliente.nome.split()[0]
    enfileirar(cliente, tipo, Conteudo(
        f"{empresa}: {nome}, {frase} {saldo} Se algo estiver errado, fale com a loja.",
        "fiado_aviso", limpar([nome, empresa, oque, reais(valor), deve])))


@transaction.atomic
def enviar_comprovante(fiado, membro):
    """Reenvio pedido na tela."""
    exigir_escrita(membro.empresa)
    Cliente.objects.select_for_update().get(pk=fiado.cliente_id, empresa=membro.empresa)
    if fiado.cancelado:
        raise RegraVioladaError("Este fiado está cancelado.")
    if not fiado.cliente.telefone_confirmado_em:
        raise RegraVioladaError("O WhatsApp do cliente ainda não foi confirmado.")
    if fiado.cliente.mensagens.filter(tipo=Mensagem.Tipo.COMPROVANTE,
                                      situacao=Mensagem.Situacao.PENDENTE).count() >= 3:
        raise RegraVioladaError("Já há comprovantes deste cliente na fila.")
    comprovante, _ = Comprovante.objects.get_or_create(fiado=fiado)
    return _enviar(comprovante)


@transaction.atomic
def responder(token, tipo, motivo="", origem=None):
    """Resposta do Cliente pelo link."""
    origem = origem or {}
    c = Comprovante.objects.select_related("fiado").get(token=token)
    # A mesma trava do financeiro: ninguém cancela o Fiado enquanto o Cliente confirma.
    cliente = Cliente.objects.select_for_update().get(pk=c.fiado.cliente_id)
    fiado = c.fiado
    if type(fiado).objects.filter(pk=fiado.pk, cancelamento__isnull=False).exists():
        raise RegraVioladaError("Este fiado foi cancelado pela loja.")
    if c.situacao == "aceito":
        raise RegraVioladaError("Você já confirmou este fiado. Para mudar algo, fale com a loja.")
    motivo = " ".join(motivo.split())[:500]
    if tipo == Resposta.Tipo.CONTESTACAO:
        if c.situacao == "contestado":
            raise RegraVioladaError("Seu aviso já foi registrado. A loja vai responder.")
        if len(motivo) < 5:
            raise RegraVioladaError("Conte o que está errado.")
    elif tipo != Resposta.Tipo.ACEITE:
        raise RegraVioladaError("Escolha confirmar ou avisar um erro.")
    resposta = Resposta.objects.create(
        comprovante=c, tipo=tipo, motivo=motivo if tipo == Resposta.Tipo.CONTESTACAO else "",
        selo=selo_do_fiado(fiado), telefone=cliente.telefone, ip=origem.get("ip"),
        aparelho=origem.get("aparelho", "")[:300])
    registrar_evento(
        Contador.travar(fiado.empresa),
        "FIADO_ACEITO" if tipo == Resposta.Tipo.ACEITE else "FIADO_CONTESTADO", fiado, None,
        {"numero": str(fiado.numero), "total": str(fiado.total), "selo_visto": resposta.selo,
         "telefone": resposta.telefone, "motivo": resposta.motivo}, origem)
    return resposta


@transaction.atomic
def replicar(fiado, texto, membro, origem=None):
    """A loja mantém o Fiado contestado, explica, e o Cliente recebe de novo."""
    exigir_gerente(membro)
    exigir_escrita(membro.empresa)
    Cliente.objects.select_for_update().get(pk=fiado.cliente_id, empresa=membro.empresa)
    c = Comprovante.objects.get(fiado=fiado)
    if fiado.cancelado or c.situacao != "contestado":
        raise RegraVioladaError("Este fiado não tem contestação em aberto.")
    texto = " ".join(texto.split())[:500]
    if len(texto) < 5:
        raise RegraVioladaError("Explique ao cliente por que o fiado está certo.")
    replica = Replica.objects.create(resposta=c.ultima_resposta, texto=texto, registrada_por=membro)
    registrar_evento(Contador.travar(membro.empresa), "CONTESTACAO_RESPONDIDA", fiado, membro,
                     {"numero": str(fiado.numero), "resposta": texto}, origem)
    if fiado.cliente.telefone_confirmado_em:
        _enviar(Comprovante.objects.get(pk=c.pk), resposta=texto)
    return replica


def contestados(fiados):
    """Filtra os Fiados com contestação ainda sem resposta da loja."""
    ultima = Resposta.objects.filter(comprovante__fiado=OuterRef("pk")).order_by("-registrada_em")
    return fiados.filter(cancelamento__isnull=True).annotate(
        _tipo=Subquery(ultima.values("tipo")[:1]), _id=Subquery(ultima.values("pk")[:1]),
    ).filter(_tipo=Resposta.Tipo.CONTESTACAO).exclude(
        Exists(Replica.objects.filter(resposta=OuterRef("_id"))))
