import hashlib
import json

from django.db import models
from django.dispatch import Signal
from django.utils import timezone

from config.base import SoInclusao
from empresas.models import Contador, Empresa, Membro


# Disparado na mesma transação. Outros apps reagem sem o financeiro conhecê-los.
evento_registrado = Signal()


def selar(conteudo):
    texto = json.dumps(conteudo, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(texto.encode()).hexdigest()


class Evento(SoInclusao):
    empresa = models.ForeignKey(Empresa, models.PROTECT, related_name="eventos")
    sequencia = models.PositiveIntegerField()
    acao = models.CharField(max_length=40)
    objeto_tipo = models.CharField(max_length=30)
    objeto_id = models.UUIDField()
    # Vazio quando quem agiu foi o Cliente, pelo link do Comprovante.
    membro = models.ForeignKey(Membro, models.PROTECT, null=True, related_name="+")
    ip = models.GenericIPAddressField(null=True)
    aparelho = models.CharField(max_length=300, blank=True)
    registrado_em = models.DateTimeField()
    # Fica nulo só quando a rotina de privacidade remove os dados pessoais.
    dados = models.JSONField(null=True)
    selo = models.CharField(max_length=64)
    codigo_anterior = models.CharField(max_length=64, blank=True)
    codigo = models.CharField(max_length=64)

    class Meta:
        ordering = ["-sequencia"]
        constraints = [
            models.UniqueConstraint(fields=["empresa", "sequencia"], name="evento_sequencia_unica"),
        ]
        indexes = [models.Index(fields=["empresa", "objeto_id"], name="evento_por_objeto")]

    @property
    def titulo(self):
        return self.acao.replace("_", " ").capitalize()

    def calcular_codigo(self):
        return selar({
            "empresa": str(self.empresa_id), "sequencia": self.sequencia, "acao": self.acao,
            "objeto_tipo": self.objeto_tipo, "objeto_id": str(self.objeto_id),
            "membro": str(self.membro_id), "ip": self.ip, "aparelho": self.aparelho,
            "registrado_em": self.registrado_em.timestamp(),
            "selo": self.selo, "anterior": self.codigo_anterior,
        })


def registrar_evento(contador: Contador, acao, objeto, membro, dados, origem=None):
    """Grava o próximo Evento. O `contador` precisa ter vindo de `Contador.travar`.

    `dados` só pode ter textos, listas e dicionários, para o Selo conferir depois.
    """
    origem = origem or {}
    evento = Evento(
        empresa_id=contador.empresa_id, sequencia=contador.ultimo_evento + 1, acao=acao,
        objeto_tipo=objeto._meta.model_name, objeto_id=objeto.pk, membro=membro,
        ip=origem.get("ip"), aparelho=origem.get("aparelho", "")[:300],
        registrado_em=timezone.now(), dados=dados, selo=selar(dados),
        codigo_anterior=contador.ultimo_codigo,
    )
    evento.codigo = evento.calcular_codigo()
    evento.save()
    contador.ultimo_evento = evento.sequencia
    contador.ultimo_codigo = evento.codigo
    contador.save()
    evento_registrado.send(sender=Evento, evento=evento, objeto=objeto)
    return evento


def conferir(empresa):
    """Devolve a sequência do primeiro Evento adulterado, ou None se tudo bate."""
    anterior, esperado = "", 1
    for e in empresa.eventos.order_by("sequencia").iterator():
        if (e.sequencia != esperado or e.codigo_anterior != anterior
                or e.codigo != e.calcular_codigo()
                or (e.dados is not None and selar(e.dados) != e.selo)):
            return esperado
        anterior, esperado = e.codigo, esperado + 1
    contador = Contador.objects.get(empresa=empresa)
    if (contador.ultimo_evento, contador.ultimo_codigo) != (esperado - 1, anterior):
        return esperado
    return None
