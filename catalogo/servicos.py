from django.db import transaction
from django.utils import timezone

from auditoria.models import registrar_evento
from catalogo.models import Produto
from config.base import RegraVioladaError
from empresas.models import Contador
from empresas.servicos import exigir_escrita, exigir_gerente


@transaction.atomic
def juntar(repetido, principal, membro, origem=None):
    """O repetido sai do catálogo e passa a apontar para o principal. Fiados não mudam."""
    exigir_gerente(membro)
    exigir_escrita(membro.empresa)
    contador = Contador.travar(membro.empresa)
    repetido.refresh_from_db()
    principal.refresh_from_db()
    if repetido.pk == principal.pk or not (repetido.ativo and principal.ativo):
        raise RegraVioladaError("Escolha dois produtos ativos e diferentes.")
    Produto.objects.filter(juntado_em=repetido).update(juntado_em=principal)
    repetido.ativo, repetido.juntado_em = False, principal
    repetido.revisado_em = timezone.now()
    repetido.save()
    registrar_evento(contador, "PRODUTOS_JUNTADOS", repetido, membro,
                     {"repetido": repetido.nome, "principal": principal.nome}, origem)
    return principal
