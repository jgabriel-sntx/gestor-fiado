from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from config.base import Endereco, Modelo
from empresas.models import Empresa, Membro


class Cliente(Modelo, Endereco):
    class Situacao(models.TextChoices):
        ATIVO = "ativo", "Ativo"
        BLOQUEADO = "bloqueado", "Bloqueado"
        ARQUIVADO = "arquivado", "Arquivado"

    empresa = models.ForeignKey(Empresa, models.PROTECT, related_name="clientes")
    nome = models.CharField("nome completo", max_length=150)
    apelido = models.CharField(max_length=60, blank=True, help_text="Como é conhecido no balcão.")
    cpf = models.CharField("CPF", max_length=14)
    nascimento = models.DateField("data de nascimento")
    telefone = models.CharField("WhatsApp", max_length=20)
    telefone_confirmado_em = models.DateTimeField(null=True, editable=False)
    limite = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True,
                                 validators=[MinValueValidator(0)],
                                 help_text="Vazio usa o limite padrão da loja.")
    dia_vencimento = models.PositiveSmallIntegerField(
        "dia de vencimento", null=True, blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(31)],
        help_text="Vazio usa o padrão da loja.")
    situacao = models.CharField("situação", max_length=10, choices=Situacao,
                                default=Situacao.ATIVO)
    motivo_bloqueio = models.CharField("motivo do bloqueio", max_length=200, blank=True)
    observacoes = models.TextField(
        "observações", blank=True, max_length=1000,
        help_text="O cliente tem direito de ver o que está escrito aqui.")
    criado_por = models.ForeignKey(Membro, models.PROTECT, related_name="+")
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome"]
        constraints = [
            models.UniqueConstraint(fields=["empresa", "cpf"], name="cliente_cpf_unico"),
        ]

    def __str__(self):
        return self.nome

    @property
    def limite_efetivo(self):
        return self.empresa.config.limite_padrao if self.limite is None else self.limite


class Autorizado(Modelo):
    cliente = models.ForeignKey(Cliente, models.PROTECT, related_name="autorizados")
    nome = models.CharField(max_length=150)
    parentesco = models.CharField("relação com o cliente", max_length=60)
    documento = models.CharField(max_length=30, blank=True)
    limite_por_compra = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True,
                                            validators=[MinValueValidator(0)])
    ativo = models.BooleanField(default=True)

    def __str__(self):
        return self.nome


class CodigoConfirmacao(Modelo):
    """Código enviado ao WhatsApp do Cliente. Guarda só o resumo, nunca o código."""

    cliente = models.ForeignKey(Cliente, models.PROTECT, related_name="codigos")
    telefone = models.CharField(max_length=13)
    resumo = models.CharField(max_length=64)
    criado_em = models.DateTimeField(auto_now_add=True)
    expira_em = models.DateTimeField()
    tentativas = models.PositiveSmallIntegerField(default=0)
    usado_em = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-criado_em"]
