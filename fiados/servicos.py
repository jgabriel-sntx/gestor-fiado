"""Única porta de escrita do financeiro.

Ordem das travas, sempre: Cliente e depois Contador.
"""
import datetime as dt
from decimal import ROUND_DOWN, Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from auditoria.models import registrar_evento
from catalogo.models import Produto, Unidade, normalizar
from clientes.models import Cliente
from config.base import RegraVioladaError
from config.formatos import arredondar, ler_dinheiro, ler_quantidade, reais
from empresas.models import Contador
from empresas.servicos import exigir_escrita, exigir_gerente
from fiados.models import (Alocacao, Baixa, Cancelamento, Estorno, Fiado, Item, Parcela)

ZERO = Decimal("0.00")
MAX_ITENS = 100


# ---------- consultas ----------

def saldo_devedor(cliente):
    return (Parcela.objects.com_saldo().filter(fiado__cliente=cliente)
            .aggregate(s=Sum("saldo"))["s"] or ZERO)


def saldo_vencido(cliente):
    return (Parcela.objects.com_saldo()
            .filter(fiado__cliente=cliente, vencimento__lt=cliente.empresa.hoje())
            .aggregate(s=Sum("saldo"))["s"] or ZERO)


def situacao(fiado):
    if fiado.cancelado:
        return "cancelado"
    parcelas = list(Parcela.objects.com_saldo().filter(fiado=fiado))
    if all(p.saldo == 0 for p in parcelas):
        return "quitado"
    if any(p.saldo > 0 and p.vencimento < fiado.empresa.hoje() for p in parcelas):
        return "vencido"
    return "parcial" if any(p.recebido > 0 for p in parcelas) else "em aberto"


# ---------- apoio ----------

def _travar_cliente(membro, cliente_id):
    exigir_escrita(membro.empresa)
    return (Cliente.objects.select_for_update(of=["self"])
            .select_related("empresa__config").get(pk=cliente_id, empresa=membro.empresa))


def _validar_data(membro, ocorrido_em):
    agora = timezone.now()
    ocorrido_em = ocorrido_em or agora
    if ocorrido_em > agora + dt.timedelta(minutes=2):
        raise RegraVioladaError("A data não pode estar no futuro.")
    if not membro.e_gerente:
        dias = membro.empresa.config.dias_retroativos_atendente
        dia = ocorrido_em.astimezone(membro.empresa.fuso).date()
        if (membro.empresa.hoje() - dia).days > dias:
            raise RegraVioladaError(
                f"O atendente só pode lançar até {dias} dia(s) para trás. Chame o gerente.")
    return ocorrido_em


def _ler_itens(linhas):
    itens = []
    if len(linhas) > MAX_ITENS:
        raise RegraVioladaError(f"Um fiado aceita até {MAX_ITENS} itens.")
    for n, linha in enumerate(linhas, 1):
        descricao = " ".join((linha.get("descricao") or "").split())
        if len(descricao) < 3:
            raise RegraVioladaError(f"Item {n}: descreva o produto com 3 letras ou mais.")
        if len(descricao) > 120:
            raise RegraVioladaError(f"Item {n}: descrição longa demais.")
        if linha.get("unidade") not in Unidade.values:
            raise RegraVioladaError(f"Item {n}: escolha a unidade.")
        quantidade = ler_quantidade(linha.get("quantidade"), f"Item {n}, quantidade")
        preco = ler_dinheiro(linha.get("preco"), f"Item {n}, preço")
        total = arredondar(quantidade * preco)
        if total <= 0:
            raise RegraVioladaError(f"Item {n}: o total dá zero.")
        itens.append(Item(ordem=n, descricao=descricao, unidade=linha["unidade"],
                          quantidade=quantidade, preco_unitario=preco, total=total))
    return itens


def _ligar_ao_catalogo(empresa, item):
    """Acha o Produto pelo nome ou cria. O catálogo se monta pelo uso."""
    nome = normalizar(item.descricao)
    base = Produto.objects.filter(empresa=empresa, nome_normalizado=nome)
    produto = base.filter(ativo=True).first()
    if produto is None:
        repetido = base.filter(juntado_em__ativo=True).select_related("juntado_em").first()
        produto = repetido.juntado_em if repetido else None
    if produto is None:
        produto = Produto.objects.create(
            empresa=empresa, nome=item.descricao, unidade=item.unidade,
            preco=item.preco_unitario, origem=Produto.Origem.AUTOMATICO)
    item.produto = produto
    if produto.unidade == item.unidade:
        item.preco_catalogo = produto.preco


def _dividir(total, partes):
    """Centavos que sobram vão para a primeira Parcela."""
    parte = (total / partes).quantize(Decimal("0.01"), ROUND_DOWN)
    return [total - parte * (partes - 1)] + [parte] * (partes - 1)


def _retrato_pessoas(empresa, cliente):
    return {
        "empresa": {"nome": empresa.nome_fantasia, "razao_social": empresa.razao_social,
                    "documento": empresa.documento, "endereco": empresa.endereco},
        "cliente": {"nome": cliente.nome, "cpf": cliente.cpf, "telefone": cliente.telefone,
                    "endereco": cliente.endereco},
    }


def _ler_motivo(motivo, minimo=5):
    motivo = " ".join((motivo or "").split())
    if len(motivo) < minimo:
        raise RegraVioladaError("Explique o motivo.")
    return motivo[:200]


# ---------- Fiado ----------

def _validar_credito(cliente, total, autorizado):
    """Levanta erro liberável pelo gerente."""
    config = cliente.empresa.config
    if config.exigir_telefone_confirmado and not cliente.telefone_confirmado_em:
        raise RegraVioladaError("O WhatsApp do cliente ainda não foi confirmado.", liberavel=True)
    limite_dia = cliente.empresa.hoje() - dt.timedelta(days=config.dias_atraso_bloqueio)
    if (Parcela.objects.em_aberto()
            .filter(fiado__cliente=cliente, vencimento__lt=limite_dia).exists()):
        raise RegraVioladaError(
            f"O cliente tem dívida vencida há mais de {config.dias_atraso_bloqueio} dias.",
            liberavel=True)
    livre = cliente.limite_efetivo - saldo_devedor(cliente)
    if total > livre:
        raise RegraVioladaError(
            f"Passa do limite. Livre: {reais(max(livre, ZERO))}. Este fiado: {reais(total)}.",
            liberavel=True)
    if (autorizado and autorizado.limite_por_compra is not None
            and total > autorizado.limite_por_compra):
        raise RegraVioladaError(
            f"{autorizado.nome} só pode retirar até {reais(autorizado.limite_por_compra)} "
            "por compra.", liberavel=True)


@transaction.atomic
def registrar_fiado(*, membro, cliente_id, chave_envio, itens=None, valor=None,
                    vencimentos=None, ocorrido_em=None, retirado_por_id=None,
                    consumo_no_local=False, observacao="", saldo_inicial=False,
                    motivo_liberacao="", substitui_id=None, origem=None):
    empresa = membro.empresa
    cliente = _travar_cliente(membro, cliente_id)

    existente = Fiado.objects.filter(empresa=empresa, chave_envio=chave_envio).first()
    if existente:
        return existente

    if cliente.situacao != Cliente.Situacao.ATIVO:
        raise RegraVioladaError(
            f"Cliente {cliente.get_situacao_display().lower()}. {cliente.motivo_bloqueio}".strip())
    ocorrido_em = _validar_data(membro, ocorrido_em)
    observacao = " ".join((observacao or "").split())[:300]

    linhas = [] if saldo_inicial else _ler_itens(itens or [])
    if linhas:
        total = sum(i.total for i in linhas)
    else:
        if saldo_inicial:
            exigir_gerente(membro)
        elif empresa.config.exigir_itens:
            raise RegraVioladaError("Adicione pelo menos um item.")
        total = ler_dinheiro(valor)
        if len(observacao) < 3:
            raise RegraVioladaError("Sem itens, descreva do que se trata na observação.")
    if total > Decimal("9999999.99"):
        raise RegraVioladaError("O total é alto demais.")

    autorizado = None
    if retirado_por_id:
        autorizado = cliente.autorizados.filter(pk=retirado_por_id, ativo=True).first()
        if autorizado is None:
            raise RegraVioladaError("Essa pessoa não está autorizada a retirar.")

    liberado_por, motivo = None, ""
    if not saldo_inicial:
        try:
            _validar_credito(cliente, total, autorizado)
        except RegraVioladaError:
            if not (membro.e_gerente and motivo_liberacao.strip()):
                raise
            liberado_por, motivo = membro, _ler_motivo(motivo_liberacao)

    substitui = None
    if substitui_id:
        substitui = Fiado.objects.filter(pk=substitui_id, cliente=cliente,
                                         cancelamento__isnull=False,
                                         substituido_por__isnull=True).first()
        if substitui is None:
            raise RegraVioladaError("O fiado a corrigir precisa estar cancelado e sem correção.")

    dia = ocorrido_em.astimezone(empresa.fuso).date()
    vencimentos = sorted(vencimentos or [
        empresa.config.vencimento_para(dia, cliente.dia_vencimento)])
    if vencimentos[0] < dia:
        raise RegraVioladaError("O vencimento não pode ser antes da compra.")
    if vencimentos[-1] > dia + dt.timedelta(days=365 * 5):
        raise RegraVioladaError("O vencimento está longe demais.")

    contador = Contador.travar(empresa)
    contador.ultimo_fiado += 1
    fiado = Fiado.objects.create(
        empresa=empresa, numero=contador.ultimo_fiado, cliente=cliente, retirado_por=autorizado,
        tipo=Fiado.Tipo.SALDO_INICIAL if saldo_inicial else Fiado.Tipo.VENDA,
        detalhamento=Fiado.Detalhamento.ITENS if linhas else Fiado.Detalhamento.SO_VALOR,
        total=total, ocorrido_em=ocorrido_em, registrado_por=membro,
        consumo_no_local=consumo_no_local, liberado_por=liberado_por, motivo_liberacao=motivo,
        substitui=substitui, observacao=observacao, chave_envio=chave_envio)
    for item in linhas:
        _ligar_ao_catalogo(empresa, item)
        item.fiado = fiado
        item.save()
    parcelas = [Parcela.objects.create(fiado=fiado, numero=n, vencimento=v, valor=p)
                for n, (v, p) in enumerate(
                    zip(vencimentos, _dividir(total, len(vencimentos))), 1)]

    registrar_evento(contador, "FIADO_REGISTRADO", fiado, membro, {
        **_retrato_pessoas(empresa, cliente),
        "id": str(fiado.pk), "numero": str(fiado.numero), "tipo": fiado.tipo,
        "total": str(total), "ocorrido_em": ocorrido_em.isoformat(),
        "registrado_em": fiado.registrado_em.isoformat(),
        "registrado_por": membro.usuario.nome,
        "retirado_por": autorizado.nome if autorizado else cliente.nome,
        "consumo_no_local": "sim" if consumo_no_local else "não",
        "observacao": observacao, "motivo_liberacao": motivo,
        "substitui": str(substitui.numero) if substitui else "",
        "itens": [{"descricao": i.descricao, "quantidade": str(i.quantidade),
                   "unidade": i.unidade, "preco": str(i.preco_unitario),
                   "total": str(i.total)} for i in linhas],
        "parcelas": [{"vencimento": p.vencimento.isoformat(), "valor": str(p.valor)}
                     for p in parcelas],
    }, origem)
    return fiado


def pode_desfazer(membro, lancamento):
    """O próprio autor, dentro do prazo. Gerente sempre pode."""
    prazo = dt.timedelta(minutes=membro.empresa.config.minutos_desfazer)
    return membro.e_gerente or (lancamento.registrado_por_id == membro.pk
                                and timezone.now() - lancamento.registrado_em <= prazo)


def _exigir_desfazer(membro, lancamento, motivo):
    if not pode_desfazer(membro, lancamento):
        raise RegraVioladaError("O prazo para desfazer passou. Chame o gerente.")
    return _ler_motivo(motivo)


@transaction.atomic
def cancelar_fiado(*, membro, fiado_id, motivo, origem=None):
    cliente_id = Fiado.objects.values_list("cliente", flat=True).get(
        pk=fiado_id, empresa=membro.empresa)
    _travar_cliente(membro, cliente_id)
    fiado = Fiado.objects.get(pk=fiado_id)
    if fiado.cancelado:
        raise RegraVioladaError("Este fiado já está cancelado.")
    if Alocacao.objects.filter(parcela__fiado=fiado, baixa__estorno__isnull=True).exists():
        raise RegraVioladaError("Este fiado já recebeu baixa. Estorne a baixa antes de cancelar.")
    motivo = _exigir_desfazer(membro, fiado, motivo)
    contador = Contador.travar(membro.empresa)
    cancelamento = Cancelamento.objects.create(fiado=fiado, motivo=motivo, registrado_por=membro)
    registrar_evento(contador, "FIADO_CANCELADO", fiado, membro,
                     {"numero": str(fiado.numero), "total": str(fiado.total), "motivo": motivo},
                     origem)
    return cancelamento


# ---------- Baixa ----------

@transaction.atomic
def registrar_baixa(*, membro, cliente_id, chave_envio, valor, forma="", motivo="",
                    observacao="", ocorrido_em=None, fiado_id=None, origem=None):
    """Recebimento (com `forma`) ou Abatimento (com `motivo`).

    Com `fiado_id`, aloca só naquele Fiado. Sem ele, vence antes recebe antes.
    """
    empresa = membro.empresa
    cliente = _travar_cliente(membro, cliente_id)
    existente = Baixa.objects.filter(empresa=empresa, chave_envio=chave_envio).first()
    if existente:
        return existente

    if bool(forma) == bool(motivo) or (forma and forma not in Baixa.Forma.values) or (
            motivo and motivo not in Baixa.Motivo.values):
        raise RegraVioladaError("Escolha a forma de pagamento ou o motivo do abatimento.")
    if motivo:
        exigir_gerente(membro)
    valor = ler_dinheiro(valor)
    ocorrido_em = _validar_data(membro, ocorrido_em)

    parcelas = Parcela.objects.em_aberto().filter(fiado__cliente=cliente)
    if fiado_id:
        parcelas = parcelas.filter(fiado=fiado_id)
    parcelas = list(parcelas)
    aberto = sum((p.saldo for p in parcelas), ZERO)
    if valor > aberto:
        raise RegraVioladaError(
            f"O valor passa do que está em aberto ({reais(aberto)}). "
            f"Diferença: {reais(valor - aberto)}.")

    contador = Contador.travar(empresa)
    contador.ultima_baixa += 1
    baixa = Baixa.objects.create(
        empresa=empresa, numero=contador.ultima_baixa, cliente=cliente,
        tipo=Baixa.Tipo.RECEBIMENTO if forma else Baixa.Tipo.ABATIMENTO,
        valor=valor, forma=forma, motivo=motivo, ocorrido_em=ocorrido_em, registrado_por=membro,
        observacao=" ".join((observacao or "").split())[:300], chave_envio=chave_envio)
    resta, partes = valor, []
    for parcela in parcelas:
        if resta == 0:
            break
        parte = min(resta, parcela.saldo)
        Alocacao.objects.create(baixa=baixa, parcela=parcela, valor=parte)
        partes.append({"fiado": str(parcela.fiado.numero), "parcela": str(parcela.numero),
                       "valor": str(parte)})
        resta -= parte

    registrar_evento(contador, "BAIXA_REGISTRADA", baixa, membro, {
        **_retrato_pessoas(empresa, cliente),
        "id": str(baixa.pk), "numero": str(baixa.numero), "tipo": baixa.tipo,
        "valor": str(valor), "forma": forma, "motivo": motivo, "observacao": baixa.observacao,
        "ocorrido_em": ocorrido_em.isoformat(),
        "registrado_em": baixa.registrado_em.isoformat(),
        "registrado_por": membro.usuario.nome, "alocacoes": partes,
    }, origem)
    return baixa


@transaction.atomic
def estornar_baixa(*, membro, baixa_id, motivo, origem=None):
    cliente_id = Baixa.objects.values_list("cliente", flat=True).get(
        pk=baixa_id, empresa=membro.empresa)
    _travar_cliente(membro, cliente_id)
    baixa = Baixa.objects.get(pk=baixa_id)
    if baixa.estornada:
        raise RegraVioladaError("Esta baixa já foi estornada.")
    motivo = _exigir_desfazer(membro, baixa, motivo)
    contador = Contador.travar(membro.empresa)
    estorno = Estorno.objects.create(baixa=baixa, motivo=motivo, registrado_por=membro)
    registrar_evento(contador, "BAIXA_ESTORNADA", baixa, membro,
                     {"numero": str(baixa.numero), "valor": str(baixa.valor), "motivo": motivo},
                     origem)
    return estorno
