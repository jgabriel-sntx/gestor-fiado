import secrets

from django.db import models

from clientes.models import Cliente  # noqa: F401  (ordem de carga dos apps)
from config.base import SoInclusao
from empresas.models import Membro
from fiados.models import Fiado


def novo_token():
    return secrets.token_urlsafe(24)


class Comprovante(SoInclusao):
    fiado = models.OneToOneField(Fiado, models.PROTECT, related_name="comprovante")
    token = models.CharField(max_length=40, unique=True, default=novo_token)
    criado_em = models.DateTimeField(auto_now_add=True)

    @property
    def ultima_resposta(self):
        return max(self.respostas.all(), key=lambda r: r.registrada_em, default=None)

    @property
    def situacao(self):
        """aguardando, aceito, contestado ou respondido (a loja manteve e explicou)."""
        ultima = self.ultima_resposta
        if ultima is None:
            return "aguardando"
        if ultima.tipo == Resposta.Tipo.ACEITE:
            return "aceito"
        return "respondido" if hasattr(ultima, "replica") else "contestado"


class Resposta(SoInclusao):
    """O que o Cliente declarou pelo link. Guarda o Selo exato que ele viu."""

    class Tipo(models.TextChoices):
        ACEITE = "aceite", "Confirmou"
        CONTESTACAO = "contestacao", "Contestou"

    comprovante = models.ForeignKey(Comprovante, models.PROTECT, related_name="respostas")
    tipo = models.CharField(max_length=12, choices=Tipo)
    motivo = models.CharField(max_length=500, blank=True)
    selo = models.CharField(max_length=64)
    telefone = models.CharField(max_length=13)
    ip = models.GenericIPAddressField(null=True)
    aparelho = models.CharField(max_length=300, blank=True)
    registrada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["registrada_em"]


class Replica(SoInclusao):
    """A loja manteve o Fiado contestado e explicou por quê."""

    resposta = models.OneToOneField(Resposta, models.PROTECT, related_name="replica")
    texto = models.CharField(max_length=500)
    registrada_por = models.ForeignKey(Membro, models.PROTECT, related_name="+")
    registrada_em = models.DateTimeField(auto_now_add=True)
