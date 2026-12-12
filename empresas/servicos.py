from django.db import transaction

from auditoria.models import registrar_evento
from config.base import RegraVioladaError
from empresas.models import Configuracao, Contador, Empresa, Membro


def exigir_escrita(empresa):
    if empresa.situacao == Empresa.Situacao.SOMENTE_LEITURA:
        raise RegraVioladaError("A loja está em modo somente leitura.")


def exigir_gerente(membro):
    if not membro.e_gerente:
        raise RegraVioladaError("Só um gerente ou o dono pode fazer isso.")


def retrato(objeto, campos):
    return {c: "" if getattr(objeto, c) is None else str(getattr(objeto, c)) for c in campos}


def salvar_com_evento(objeto, membro, campos, acao_criar, acao_alterar, origem=None):
    """Salva um cadastro e registra o que mudou, com antes e depois."""
    with transaction.atomic():
        exigir_escrita(membro.empresa)
        novo = objeto._state.adding
        contador = Contador.travar(membro.empresa)
        antes = {} if novo else retrato(type(objeto).objects.get(pk=objeto.pk), campos)
        objeto.save()
        depois = retrato(objeto, campos)
        mudou = {c: {"antes": antes.get(c, ""), "depois": v}
                 for c, v in depois.items() if antes.get(c, "") != v}
        if novo or mudou:
            registrar_evento(contador, acao_criar if novo else acao_alterar, objeto, membro,
                             mudou, origem)
    return objeto


@transaction.atomic
def criar_empresa(empresa, usuario, origem=None):
    usuario.save()
    empresa.save()
    Configuracao.objects.create(
        empresa=empresa, consumo_no_local_padrao=empresa.segmento == Empresa.Segmento.BAR)
    Contador.objects.create(empresa=empresa)
    dono = Membro.objects.create(empresa=empresa, usuario=usuario, papel=Membro.Papel.DONO)
    registrar_evento(Contador.travar(empresa), "EMPRESA_CRIADA", empresa, dono,
                     {"nome": empresa.nome_fantasia, "documento": empresa.documento}, origem)
    return dono


@transaction.atomic
def alterar_membro(alvo, *, papel, ativo, membro, origem=None):
    if not membro.e_dono:
        raise RegraVioladaError("Só o dono cuida da equipe.")
    Contador.travar(membro.empresa)  # evita dois donos se removerem ao mesmo tempo
    donos = Membro.objects.filter(empresa=membro.empresa, papel=Membro.Papel.DONO, ativo=True)
    if not (papel == Membro.Papel.DONO and ativo) and not donos.exclude(pk=alvo.pk).exists():
        raise RegraVioladaError("A loja precisa de pelo menos um dono ativo.")
    alvo.papel, alvo.ativo = papel, ativo
    return salvar_com_evento(alvo, membro, ["papel", "ativo"], "MEMBRO_INCLUIDO",
                             "MEMBRO_ALTERADO", origem)
