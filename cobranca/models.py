from django.db import models

from clientes.models import Cliente
from config.base import SoInclusao
from empresas.models import Membro


class Promessa(SoInclusao):
    """A data em que o Cliente disse que vai pagar. Vale sempre a última."""

    cliente = models.ForeignKey(Cliente, models.PROTECT, related_name="promessas")
    data = models.DateField()
    registrada_por = models.ForeignKey(Membro, models.PROTECT, related_name="+")
    registrada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-registrada_em"]
