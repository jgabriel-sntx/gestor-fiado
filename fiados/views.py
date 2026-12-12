import csv
import datetime as dt
import uuid
from decimal import Decimal

from django import forms
from django.contrib import messages
from django.db import transaction
from django.db.models import Sum
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from auditoria.models import registrar_evento
from catalogo.models import Unidade
from clientes.views import buscar_cliente, com_dividas
from comprovacao.models import Comprovante
from comprovacao.servicos import contestados, endereco_publico
from config.base import RegraVioladaError
from config.formatos import decimal_br, quantidade
from empresas.acesso import acesso, origem, tentar
from empresas.models import Contador
from fiados.models import Baixa, Fiado, Parcela
from fiados.servicos import (cancelar_fiado, estornar_baixa, pode_desfazer, registrar_baixa,
                             registrar_fiado, saldo_devedor, situacao)
from mensageria import baileys, usa_baileys


@acesso()
def painel(request):
    if not request.membro.e_gerente:
        return redirect("clientes")
    empresa, hoje = request.membro.empresa, request.membro.empresa.hoje()
    parcelas = Parcela.objects.com_saldo().filter(fiado__empresa=empresa)

    def soma(qs):
        return qs.aggregate(s=Sum("saldo"))["s"] or 0
    inicio_mes = dt.datetime(hoje.year, hoje.month, 1, tzinfo=empresa.fuso)
    recebido = empresa.baixas.filter(
        tipo=Baixa.Tipo.RECEBIMENTO, estorno__isnull=True, ocorrido_em__gte=inicio_mes
    ).aggregate(s=Sum("valor"))["s"] or 0
    return render(request, "fiados/painel.html", {
        "total": soma(parcelas),
        "vencido": soma(parcelas.filter(vencimento__lt=hoje)),
        "semana": soma(parcelas.filter(vencimento__range=(hoje, hoje + dt.timedelta(days=7)))),
        "recebido": recebido,
        "maiores": com_dividas(empresa.clientes, hoje).filter(deve__gt=0).order_by("-deve")[:8],
        "ultimos": empresa.fiados.select_related("cliente", "cancelamento")
        .order_by("-registrado_em")[:8],
        "sem_whatsapp": request.membro.e_dono and usa_baileys()
        and baileys.estado(empresa)["estado"] != "conectado",
        "contestados": contestados(empresa.fiados).select_related("cliente"),
        "falhas": empresa.mensagens.filter(situacao="falhou").count(),
        "produtos_novos": empresa.produtos.filter(
            ativo=True, origem="automatico", revisado_em=None).count()})


def _ler(campo, texto, nome):
    """Campo opcional: vazio vira None."""
    try:
        return campo.clean(texto)
    except forms.ValidationError as erro:
        raise RegraVioladaError(f"{nome}: valor inválido.") from erro


def _chave(request):
    return _ler(forms.UUIDField(), request.POST.get("chave_envio"), "Envio")


def _quando(request):
    return _ler(forms.DateTimeField(required=False, input_formats=["%Y-%m-%dT%H:%M"]),
                request.POST.get("ocorrido_em"), "Data")


def _linhas_do_post(post):
    nomes = ["descricao", "quantidade", "unidade", "preco"]
    colunas = [post.getlist(f"item_{n}") for n in nomes]
    linhas = [dict(zip(nomes, v)) for v in zip(*colunas)]
    return [x for x in linhas if x["descricao"].strip() or x["preco"].strip()]


def _linhas_do_fiado(fiado):
    return [{"descricao": i.descricao, "quantidade": quantidade(i.quantidade),
             "unidade": i.unidade, "preco": decimal_br(i.preco_unitario)}
            for i in fiado.itens.all()]


@acesso()
def novo(request, pk, saldo_inicial=False):
    cliente, membro = buscar_cliente(request, pk), request.membro
    if saldo_inicial and not membro.e_gerente:
        raise Http404
    corrige = None
    if ref := request.GET.get("corrige"):
        try:
            corrige = cliente.fiados.filter(pk=uuid.UUID(ref), cancelamento__isnull=False).first()
        except ValueError:
            raise Http404 from None
    dados, erro, liberavel = request.POST, None, False
    linhas = _linhas_do_fiado(corrige) if corrige else []
    if request.method == "POST":
        linhas = _linhas_do_post(dados)
        try:
            vencimento = _ler(forms.DateField(required=False), dados.get("vencimento"),
                              "Vencimento")
            fiado = registrar_fiado(
                membro=membro, cliente_id=cliente.pk, chave_envio=_chave(request), itens=linhas,
                valor=dados.get("valor"), vencimentos=[vencimento] if vencimento else None,
                ocorrido_em=_quando(request), retirado_por_id=_ler(
                    forms.UUIDField(required=False), dados.get("retirado_por"), "Quem retirou"),
                consumo_no_local="consumo_no_local" in dados,
                observacao=dados.get("observacao", ""), saldo_inicial=saldo_inicial,
                motivo_liberacao=dados.get("motivo_liberacao", ""),
                substitui_id=corrige.pk if corrige else None, origem=origem(request))
        except RegraVioladaError as e:
            erro, liberavel = str(e), e.liberavel
        else:
            messages.success(request, f"{fiado} registrado.")
            return redirect("cliente", cliente.pk)
    ultimo = cliente.fiados.filter(cancelamento__isnull=True, detalhamento="itens").first()
    config, hoje = membro.empresa.config, membro.empresa.hoje()
    deve = saldo_devedor(cliente)
    return render(request, "fiados/novo.html", {
        "cliente": cliente, "saldo_inicial": saldo_inicial, "corrige": corrige, "erro": erro,
        "liberavel": liberavel, "linhas": linhas, "dados": dados,
        "chave_envio": dados.get("chave_envio") or uuid.uuid4(),
        "ultima_compra": _linhas_do_fiado(ultimo) if ultimo else [],
        "unidades": Unidade.values, "autorizados": cliente.autorizados.filter(ativo=True),
        "vencimento": dados.get("vencimento") or config.vencimento_para(
            hoje, cliente.dia_vencimento).isoformat(),
        "consumo": "consumo_no_local" in dados if dados else config.consumo_no_local_padrao,
        "so_valor": saldo_inicial or not config.exigir_itens,
        "deve": deve, "livre": max(cliente.limite_efetivo - deve, Decimal(0)),
    }, status=422 if erro else 200)


@acesso()
def receber(request, pk):
    cliente, dados, erro = buscar_cliente(request, pk), request.POST, None
    abatimento = request.membro.e_gerente and "abatimento" in request.GET
    if request.method == "POST":
        try:
            baixa = registrar_baixa(
                membro=request.membro, cliente_id=cliente.pk, chave_envio=_chave(request),
                valor=dados.get("valor"), forma="" if abatimento else dados.get("forma", ""),
                motivo=dados.get("motivo", "") if abatimento else "",
                observacao=dados.get("observacao", ""), ocorrido_em=_quando(request),
                fiado_id=_ler(forms.UUIDField(required=False), dados.get("fiado"), "Fiado"),
                origem=origem(request))
        except RegraVioladaError as e:
            erro = str(e)
        else:
            messages.success(request, f"{baixa.get_tipo_display()} {baixa.numero} registrado.")
            return redirect("cliente", cliente.pk)
    abertas = list(Parcela.objects.em_aberto().filter(fiado__cliente=cliente)
                   .select_related("fiado"))
    return render(request, "fiados/receber.html", {
        "cliente": cliente, "abatimento": abatimento, "abertas": abertas, "erro": erro,
        "dados": dados, "deve": sum(p.saldo for p in abertas), "hoje": request.membro.empresa.hoje(),
        "escolhido": dados.get("fiado") or request.GET.get("fiado", ""),
        "opcoes": Baixa.Motivo.choices if abatimento else Baixa.Forma.choices,
        "chave_envio": dados.get("chave_envio") or uuid.uuid4(),
    }, status=422 if erro else 200)


@acesso()
def detalhe(request, pk):
    fiado = get_object_or_404(
        Fiado.objects.select_related("cliente", "cancelamento__registrado_por__usuario",
                                     "registrado_por__usuario", "liberado_por__usuario",
                                     "retirado_por", "empresa", "substitui"),
        pk=pk, empresa=request.membro.empresa)
    baixas = (Baixa.objects.filter(alocacoes__parcela__fiado=fiado)
              .annotate(neste=Sum("alocacoes__valor"))
              .select_related("estorno", "registrado_por__usuario"))
    parcelas = (fiado.parcelas.all() if fiado.cancelado
                else Parcela.objects.com_saldo().filter(fiado=fiado).order_by("numero"))
    for b in baixas:
        b.desfazivel = not b.estornada and pode_desfazer(request.membro, b)
    ativas = any(not b.estornada for b in baixas)
    comprovante = Comprovante.objects.filter(fiado=fiado).first()
    return render(request, "fiados/detalhe.html", {
        "comprovante": comprovante,
        "link": endereco_publico(comprovante) if comprovante else "",
        "respostas": comprovante.respostas.select_related("replica__registrada_por__usuario")
        if comprovante else [],
        "fiado": fiado, "cliente": fiado.cliente, "situacao": situacao(fiado),
        "itens": fiado.itens.all(), "parcelas": parcelas, "baixas": baixas,
        "corrigido_por": getattr(fiado, "substituido_por", None),
        "pode_cancelar": not fiado.cancelado and not ativas
        and pode_desfazer(request.membro, fiado),
        "evento": fiado.empresa.eventos.filter(objeto_id=fiado.pk, acao="FIADO_REGISTRADO").first()})


@acesso()
@require_POST
def cancelar(request, pk):
    fiado = get_object_or_404(Fiado, pk=pk, empresa=request.membro.empresa)
    tentar(request, f"{fiado} cancelado.", cancelar_fiado, membro=request.membro, fiado_id=pk,
           motivo=request.POST.get("motivo", ""), origem=origem(request))
    return redirect("fiado", pk)


@acesso()
@require_POST
def estornar(request, pk):
    baixa = get_object_or_404(Baixa, pk=pk, empresa=request.membro.empresa)
    tentar(request, "Baixa estornada.", estornar_baixa, membro=request.membro, baixa_id=pk,
           motivo=request.POST.get("motivo", ""), origem=origem(request))
    return redirect("cliente", baixa.cliente_id)


def _celula(valor):
    """Impede que a planilha execute como fórmula um texto digitado por alguém."""
    texto = str(valor)
    return "'" + texto if texto[:1] in ("=", "+", "-", "@", "\t", "\r") else texto


@acesso("dono")
@require_POST
def exportar(request, qual):

    membro = request.membro
    empresa = membro.empresa
    if qual == "clientes":
        cabecalho = ["Nome", "Apelido", "CPF", "WhatsApp", "Endereço", "Deve", "Vencido"]
        linhas = [[c.nome, c.apelido, c.cpf, c.telefone, c.endereco, decimal_br(c.deve),
                   decimal_br(c.vencido)]
                  for c in com_dividas(empresa.clientes.all(), empresa.hoje())]
    elif qual == "lancamentos":
        def dia(d):
            return timezone.localtime(d).strftime("%d/%m/%Y %H:%M")
        cabecalho = ["Data", "Tipo", "Número", "Cliente", "Valor", "Detalhe", "Situação"]
        linhas = [[dia(f.ocorrido_em), "Fiado", f.numero, f.cliente.nome, decimal_br(f.total),
                   "; ".join(i.descricao for i in f.itens.all()) or f.observacao,
                   "cancelado" if f.cancelado else "válido"]
                  for f in empresa.fiados.select_related("cliente", "cancelamento")
                  .prefetch_related("itens")]
        linhas += [[dia(b.ocorrido_em), b.get_tipo_display(), b.numero, b.cliente.nome,
                    decimal_br(b.valor), b.titulo, "estornado" if b.estornada else "válido"]
                   for b in empresa.baixas.select_related("cliente", "estorno")]
    else:
        raise Http404
    with transaction.atomic():
        registrar_evento(Contador.travar(empresa), "DADOS_EXPORTADOS", empresa, membro,
                         {"arquivo": qual, "linhas": str(len(linhas))}, origem(request))
    resposta = HttpResponse("﻿", content_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="{qual}.csv"'})
    saida = csv.writer(resposta, delimiter=";")
    saida.writerow(cabecalho)
    saida.writerows([_celula(v) for v in linha] for linha in linhas)
    return resposta
