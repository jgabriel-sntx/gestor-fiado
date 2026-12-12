"""Lembretes e cobrança. As regras de respeito ao Cliente valem também no envio manual."""
import datetime as dt

from django.db import transaction
from django.utils import timezone

from auditoria.models import registrar_evento
from clientes.models import Cliente
from cobranca.models import Promessa
from comprovacao.servicos import contestados
from config.base import RegraVioladaError
from config.formatos import reais
from empresas.models import Contador, Empresa
from empresas.servicos import exigir_escrita, exigir_gerente
from fiados.models import Fiado, Parcela
from mensageria.fila import enfileirar
from mensageria.modelos import Conteudo, cabe, limpar
from mensageria.models import Mensagem

HORA_INICIO, HORA_FIM = 8, 18


def parcelas_cobraveis(empresa):
    """Em aberto e sem contestação pendente."""
    return (Parcela.objects.em_aberto().filter(fiado__empresa=empresa)
            .exclude(fiado__in=contestados(Fiado.objects.filter(empresa=empresa)).values("pk")))


def no_horario(empresa):
    agora = timezone.now().astimezone(empresa.fuso)
    return agora.weekday() < 6 and HORA_INICIO <= agora.hour < HORA_FIM


def promessa_ativa(cliente):
    ultima = cliente.promessas.first()
    return ultima if ultima and ultima.data >= cliente.empresa.hoje() else None


def impedimento(cliente):
    """Motivo para não cobrar agora, ou texto vazio."""
    if cliente.empresa.situacao == Empresa.Situacao.SOMENTE_LEITURA:
        return "A loja está em modo somente leitura."
    if not cliente.telefone_confirmado_em:
        return "O WhatsApp do cliente não está confirmado."
    if not no_horario(cliente.empresa):
        return f"Cobrança só de segunda a sábado, das {HORA_INICIO}h às {HORA_FIM}h."
    if p := promessa_ativa(cliente):
        return f"O cliente prometeu pagar até {p.data:%d/%m/%Y}."
    return ""


def _a_cobrar(cliente):
    """Vencidas e as que vencem dentro do primeiro lembrete."""
    antes = max(0, -min(cliente.empresa.config.lembretes))
    return parcelas_cobraveis(cliente.empresa).filter(
        fiado__cliente=cliente, vencimento__lte=cliente.empresa.hoje() + dt.timedelta(days=antes)
    ).select_related("fiado")


def montar_cobranca(cliente):
    """Conteúdo com os valores de agora, ou None se não há o que cobrar."""
    parcelas, hoje, e = list(_a_cobrar(cliente)), cliente.empresa.hoje(), cliente.empresa
    if not parcelas:
        return None

    def quando(p):
        verbo = "venceu" if p.vencimento < hoje else "vence"
        return "vence hoje" if p.vencimento == hoje else f"{verbo} em {p.vencimento:%d/%m/%Y}"
    linhas = [f"Fiado {p.fiado.numero}: {reais(p.saldo)}, {quando(p)}" for p in parcelas[:15]]
    if len(parcelas) > 15:
        linhas.append(f"e mais {len(parcelas) - 15} fiados")
    # Nome, endereço e documento da loja são exigidos pelo art. 42-A do CDC.
    nome, total = cliente.nome.split()[0], reais(sum(p.saldo for p in parcelas))
    loja = f"{e.razao_social or e.nome_fantasia}, {e.get_tipo_documento_display()} {e.documento}"
    texto = "\n".join([
        f"{e}: olá, {nome}. Um lembrete do seu fiado:", "", *linhas, "",
        f"Total: {total}", "",
        "Se já pagou ou se algo estiver errado, fale com a loja.", "",
        loja, e.endereco])
    # A API oficial recebe a lista em uma linha só. Se não couber, resume.
    valores = limpar([nome, e, "; ".join(linhas), total, f"{loja}, {e.endereco}"])
    if not cabe("fiado_lembrete", valores):
        valores[2] = f"{len(parcelas)} fiados em aberto"
    return Conteudo(texto, "fiado_lembrete", valores)


def _enfileirar(cliente):
    return enfileirar(cliente, Mensagem.Tipo.COBRANCA, montar_cobranca(cliente),
                      chave=f"cobranca:{cliente.pk}:{cliente.empresa.hoje()}")


def gerar_lembretes():
    """Régua automática. Pode rodar quantas vezes quiser: a chave impede repetir no dia."""
    total = 0
    empresas = (Empresa.objects.filter(config__cobranca_automatica=True)
                .exclude(situacao=Empresa.Situacao.SOMENTE_LEITURA).select_related("config"))
    for empresa in empresas:
        if not no_horario(empresa):
            continue
        dias = [empresa.hoje() - dt.timedelta(days=d) for d in empresa.config.lembretes]
        ids = parcelas_cobraveis(empresa).filter(vencimento__in=dias).values_list(
            "fiado__cliente", flat=True)
        for cliente in Cliente.objects.filter(pk__in=set(ids)).select_related("empresa__config"):
            if not impedimento(cliente) and _enfileirar(cliente):
                total += 1
    return total


def cobrar_agora(cliente, membro):
    exigir_gerente(membro)
    exigir_escrita(membro.empresa)
    if motivo := impedimento(cliente):
        raise RegraVioladaError(motivo)
    if not montar_cobranca(cliente):
        raise RegraVioladaError("Não há dívida vencida nem perto de vencer para cobrar.")
    mensagem = _enfileirar(cliente)
    if mensagem is None:
        raise RegraVioladaError("Este cliente já foi cobrado hoje.")
    return mensagem


@transaction.atomic
def registrar_promessa(cliente, data, membro, origem=None):
    exigir_escrita(membro.empresa)
    hoje = membro.empresa.hoje()
    if not hoje <= data <= hoje + dt.timedelta(days=60):
        raise RegraVioladaError("A promessa deve ser de hoje até 60 dias.")
    promessa = Promessa.objects.create(cliente=cliente, data=data, registrada_por=membro)
    registrar_evento(Contador.travar(membro.empresa), "PROMESSA_REGISTRADA", cliente, membro,
                     {"data": data.isoformat()}, origem)
    return promessa
