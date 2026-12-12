import unicodedata

from django.db import models

from config.base import Modelo
from empresas.models import Empresa


def normalizar(texto):
    """'  Arroz  5KG ' e 'arroz 5kg' são o mesmo produto."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", texto)
                         if not unicodedata.combining(c))
    return " ".join(sem_acento.lower().split())


class Unidade(models.TextChoices):
    UN = "un", "un"
    KG = "kg", "kg"
    G = "g", "g"
    L = "l", "l"
    ML = "ml", "ml"
    M = "m", "m"
    CX = "cx", "cx"
    PCT = "pct", "pct"


class Produto(Modelo):
    class Origem(models.TextChoices):
        MANUAL = "manual", "Cadastrado"
        AUTOMATICO = "automatico", "Criado na venda"

    empresa = models.ForeignKey(Empresa, models.PROTECT, related_name="produtos")
    nome = models.CharField(max_length=120)
    nome_normalizado = models.CharField(max_length=120, editable=False)
    unidade = models.CharField(max_length=3, choices=Unidade, default=Unidade.UN)
    preco = models.DecimalField("preço", max_digits=10, decimal_places=2)
    codigo_barras = models.CharField("código de barras", max_length=20, blank=True)
    origem = models.CharField(max_length=10, choices=Origem, default=Origem.MANUAL, editable=False)
    revisado_em = models.DateTimeField(null=True, editable=False)
    juntado_em = models.ForeignKey("self", models.PROTECT, null=True, editable=False,
                                   related_name="repetidos")
    ativo = models.BooleanField(default=True)

    class Meta:
        ordering = ["nome"]
        constraints = [
            models.UniqueConstraint(fields=["empresa", "nome_normalizado"],
                                    condition=models.Q(ativo=True), name="produto_nome_unico"),
            models.UniqueConstraint(fields=["empresa", "codigo_barras"],
                                    condition=models.Q(ativo=True) & ~models.Q(codigo_barras=""),
                                    name="produto_codigo_unico"),
            models.CheckConstraint(condition=models.Q(preco__gt=0), name="produto_preco_positivo"),
        ]

    def save(self, *args, **kwargs):
        self.nome = " ".join(self.nome.split())
        self.nome_normalizado = normalizar(self.nome)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.nome
