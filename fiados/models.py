from decimal import Decimal

from django.db import models
from django.db.models import DecimalField, F, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce

from catalogo.models import Produto, Unidade
from clientes.models import Autorizado, Cliente
from config.base import SoInclusao
from empresas.models import Empresa, Membro

DINHEIRO = DecimalField(max_digits=12, decimal_places=2)
ZERO = Value(Decimal("0.00"), output_field=DINHEIRO)


def dinheiro(**kw):
    return models.DecimalField(max_digits=12, decimal_places=2, **kw)


class Fiado(SoInclusao):
    class Tipo(models.TextChoices):
        VENDA = "venda", "Venda"
        SALDO_INICIAL = "saldo_inicial", "Saldo inicial"

    class Detalhamento(models.TextChoices):
        ITENS = "itens", "Com itens"
        SO_VALOR = "so_valor", "Só valor"

    empresa = models.ForeignKey(Empresa, models.PROTECT, related_name="fiados")
    numero = models.PositiveIntegerField()
    cliente = models.ForeignKey(Cliente, models.PROTECT, related_name="fiados")
    retirado_por = models.ForeignKey(Autorizado, models.PROTECT, null=True, related_name="fiados")
    tipo = models.CharField(max_length=14, choices=Tipo, default=Tipo.VENDA)
    detalhamento = models.CharField(max_length=10, choices=Detalhamento)
    total = dinheiro()
    ocorrido_em = models.DateTimeField()
    registrado_em = models.DateTimeField(auto_now_add=True)
    registrado_por = models.ForeignKey(Membro, models.PROTECT, related_name="+")
    consumo_no_local = models.BooleanField(default=False)
    liberado_por = models.ForeignKey(Membro, models.PROTECT, null=True, related_name="+")
    motivo_liberacao = models.CharField(max_length=200, blank=True)
    substitui = models.OneToOneField("self", models.PROTECT, null=True,
                                     related_name="substituido_por")
    observacao = models.CharField(max_length=300, blank=True)
    chave_envio = models.UUIDField()

    class Meta:
        ordering = ["-ocorrido_em", "-numero"]
        constraints = [
            models.UniqueConstraint(fields=["empresa", "numero"], name="fiado_numero_unico"),
            models.UniqueConstraint(fields=["empresa", "chave_envio"], name="fiado_envio_unico"),
            models.CheckConstraint(condition=Q(total__gt=0), name="fiado_total_positivo"),
            models.CheckConstraint(condition=Q(detalhamento="itens") | ~Q(observacao=""),
                                   name="fiado_so_valor_tem_observacao"),
        ]

    def __str__(self):
        return f"Fiado {self.numero}"

    @property
    def cancelado(self):
        return hasattr(self, "cancelamento")

    @property
    def lancado_depois(self):
        return (self.registrado_em - self.ocorrido_em).total_seconds() > 3600


class Item(SoInclusao):
    """Fotografia do que foi levado. Mudar o Produto depois não muda o Item."""

    fiado = models.ForeignKey(Fiado, models.PROTECT, related_name="itens")
    produto = models.ForeignKey(Produto, models.PROTECT, null=True, related_name="itens")
    ordem = models.PositiveSmallIntegerField()
    descricao = models.CharField(max_length=120)
    unidade = models.CharField(max_length=3, choices=Unidade)
    quantidade = models.DecimalField(max_digits=9, decimal_places=3)
    preco_unitario = dinheiro()
    preco_catalogo = dinheiro(null=True)
    total = dinheiro()

    class Meta:
        ordering = ["ordem"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantidade__gt=0, preco_unitario__gt=0, total__gt=0),
                name="item_valores_positivos"),
        ]


class ParcelaQuerySet(models.QuerySet):
    def com_saldo(self):
        """Só Parcelas de Fiados não cancelados, com `recebido` e `saldo`."""
        recebido = (Alocacao.objects.filter(parcela=OuterRef("pk"), baixa__estorno__isnull=True)
                    .order_by().values("parcela").annotate(s=Sum("valor")).values("s"))
        return (self.filter(fiado__cancelamento__isnull=True)
                .annotate(recebido=Coalesce(Subquery(recebido, output_field=DINHEIRO), ZERO))
                .annotate(saldo=F("valor") - F("recebido")))

    def em_aberto(self):
        """Da que vence antes para a que vence depois; no empate, compra mais antiga."""
        return self.com_saldo().filter(saldo__gt=0).order_by(
            "vencimento", "fiado__ocorrido_em", "fiado__numero", "numero")


class Parcela(SoInclusao):
    fiado = models.ForeignKey(Fiado, models.PROTECT, related_name="parcelas")
    numero = models.PositiveSmallIntegerField()
    vencimento = models.DateField()
    valor = dinheiro()

    objects = ParcelaQuerySet.as_manager()

    class Meta:
        ordering = ["numero"]
        constraints = [
            models.UniqueConstraint(fields=["fiado", "numero"], name="parcela_numero_unico"),
            models.CheckConstraint(condition=Q(valor__gt=0), name="parcela_valor_positivo"),
        ]


class Cancelamento(SoInclusao):
    fiado = models.OneToOneField(Fiado, models.PROTECT, related_name="cancelamento")
    motivo = models.CharField(max_length=200)
    registrado_por = models.ForeignKey(Membro, models.PROTECT, related_name="+")
    registrado_em = models.DateTimeField(auto_now_add=True)


class Baixa(SoInclusao):
    class Tipo(models.TextChoices):
        RECEBIMENTO = "recebimento", "Recebimento"
        ABATIMENTO = "abatimento", "Abatimento"

    class Forma(models.TextChoices):
        DINHEIRO = "dinheiro", "Dinheiro"
        PIX = "pix", "Pix"
        DEBITO = "debito", "Cartão de débito"
        CREDITO = "credito", "Cartão de crédito"
        TRANSFERENCIA = "transferencia", "Transferência"
        OUTRA = "outra", "Outra forma"

    class Motivo(models.TextChoices):
        DESCONTO = "desconto", "Desconto"
        DEVOLUCAO = "devolucao", "Devolução de produto"
        CORRECAO = "correcao", "Correção de valor"
        PERDAO = "perdao", "Perdão da dívida"

    empresa = models.ForeignKey(Empresa, models.PROTECT, related_name="baixas")
    numero = models.PositiveIntegerField()
    cliente = models.ForeignKey(Cliente, models.PROTECT, related_name="baixas")
    tipo = models.CharField(max_length=12, choices=Tipo)
    valor = dinheiro()
    forma = models.CharField(max_length=14, choices=Forma, blank=True)
    motivo = models.CharField(max_length=10, choices=Motivo, blank=True)
    observacao = models.CharField(max_length=300, blank=True)
    ocorrido_em = models.DateTimeField()
    registrado_em = models.DateTimeField(auto_now_add=True)
    registrado_por = models.ForeignKey(Membro, models.PROTECT, related_name="+")
    chave_envio = models.UUIDField()

    class Meta:
        ordering = ["-ocorrido_em", "-numero"]
        constraints = [
            models.UniqueConstraint(fields=["empresa", "numero"], name="baixa_numero_unico"),
            models.UniqueConstraint(fields=["empresa", "chave_envio"], name="baixa_envio_unico"),
            models.CheckConstraint(condition=Q(valor__gt=0), name="baixa_valor_positivo"),
            models.CheckConstraint(
                condition=(Q(tipo="recebimento", motivo="") & ~Q(forma=""))
                | (Q(tipo="abatimento", forma="") & ~Q(motivo="")),
                name="baixa_forma_ou_motivo"),
        ]

    @property
    def estornada(self):
        return hasattr(self, "estorno")

    @property
    def titulo(self):
        return self.get_forma_display() if self.forma else self.get_motivo_display()


class Alocacao(SoInclusao):
    baixa = models.ForeignKey(Baixa, models.PROTECT, related_name="alocacoes")
    parcela = models.ForeignKey(Parcela, models.PROTECT, related_name="alocacoes")
    valor = dinheiro()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["baixa", "parcela"], name="alocacao_unica"),
            models.CheckConstraint(condition=Q(valor__gt=0), name="alocacao_valor_positivo"),
        ]


class Estorno(SoInclusao):
    baixa = models.OneToOneField(Baixa, models.PROTECT, related_name="estorno")
    motivo = models.CharField(max_length=200)
    registrado_por = models.ForeignKey(Membro, models.PROTECT, related_name="+")
    registrado_em = models.DateTimeField(auto_now_add=True)
