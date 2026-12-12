import calendar
import datetime as dt
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone

from config.base import Endereco, Modelo


class Empresa(Modelo, Endereco):
    class Situacao(models.TextChoices):
        TESTE = "teste", "Em teste"
        ATIVA = "ativa", "Ativa"
        SOMENTE_LEITURA = "somente_leitura", "Somente leitura"

    class Documento(models.TextChoices):
        CNPJ = "cnpj", "CNPJ"
        CPF = "cpf", "CPF"

    class Segmento(models.TextChoices):
        MERCADO = "mercado", "Mercado ou mercearia"
        BAR = "bar", "Bar, lanchonete ou restaurante"
        FARMACIA = "farmacia", "Farmácia"
        ROUPAS = "roupas", "Roupas e calçados"
        CONSTRUCAO = "construcao", "Material de construção"
        OUTRO = "outro", "Outro"

    class Fuso(models.TextChoices):
        BRASILIA = "America/Sao_Paulo", "Brasília"
        MANAUS = "America/Manaus", "Amazonas, MT, MS, RO e RR"
        RIO_BRANCO = "America/Rio_Branco", "Acre"
        NORONHA = "America/Noronha", "Fernando de Noronha"

    nome_fantasia = models.CharField("nome da loja", max_length=120)
    razao_social = models.CharField("razão social", max_length=150, blank=True)
    tipo_documento = models.CharField(
        "tipo de documento", max_length=4, choices=Documento, default=Documento.CNPJ)
    documento = models.CharField("CPF ou CNPJ", max_length=18)
    telefone = models.CharField(max_length=20)
    segmento = models.CharField(max_length=12, choices=Segmento, default=Segmento.MERCADO)
    fuso_horario = models.CharField(
        "fuso horário", max_length=40, choices=Fuso, default=Fuso.BRASILIA)
    situacao = models.CharField(max_length=16, choices=Situacao, default=Situacao.TESTE)
    criada_em = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.nome_fantasia

    @property
    def fuso(self):
        return ZoneInfo(self.fuso_horario)

    def hoje(self):
        return timezone.now().astimezone(self.fuso).date()


class Configuracao(Modelo):
    empresa = models.OneToOneField(Empresa, models.PROTECT, related_name="config")
    exigir_itens = models.BooleanField(
        "exigir itens no fiado", default=True,
        help_text="Desligado, aceita fiado só com o valor, que é uma prova mais fraca.")
    exigir_telefone_confirmado = models.BooleanField(
        "só vender a cliente com WhatsApp confirmado", default=True)
    limite_padrao = models.DecimalField(
        "limite padrão por cliente", max_digits=10, decimal_places=2, default=300,
        validators=[MinValueValidator(0)])
    dia_vencimento = models.PositiveSmallIntegerField(
        "dia de vencimento", default=10,
        validators=[MinValueValidator(1), MaxValueValidator(31)])
    dias_minimos_vencimento = models.PositiveSmallIntegerField(
        "mínimo de dias até vencer", default=5, validators=[MaxValueValidator(60)])
    dias_atraso_bloqueio = models.PositiveSmallIntegerField(
        "bloquear fiado novo com atraso acima de (dias)", default=30)
    dias_retroativos_atendente = models.PositiveSmallIntegerField(
        "dias que o atendente pode lançar para trás", default=1)
    minutos_desfazer = models.PositiveSmallIntegerField(
        "minutos para desfazer o próprio lançamento", default=10)
    consumo_no_local_padrao = models.BooleanField(
        "o consumo costuma ser no local", default=False)

    enviar_comprovantes = models.BooleanField(
        "enviar comprovante por WhatsApp a cada lançamento", default=True)
    cobranca_automatica = models.BooleanField(
        "enviar lembretes de cobrança sozinho", default=False,
        help_text="De segunda a sábado, das 8h às 18h, no máximo um por dia para cada cliente.")
    dias_lembretes = models.CharField(
        "dias dos lembretes", max_length=40, default="-3, 0, 3, 10",
        validators=[RegexValidator(r"^\s*-?\d{1,2}(\s*,\s*-?\d{1,2}){0,7}\s*$",
                                   "Use números separados por vírgula, como -3, 0, 3, 10.")],
        help_text="-3 é três dias antes de vencer, 0 é no dia, 3 é três dias depois.")

    @property
    def lembretes(self):
        return [int(d) for d in self.dias_lembretes.split(",")]

    def vencimento_para(self, data, dia=None):
        """Próximo dia de vencimento que respeita o mínimo de dias."""
        dia = dia or self.dia_vencimento
        ano, mes = data.year, data.month
        while True:
            vence = dt.date(ano, mes, min(dia, calendar.monthrange(ano, mes)[1]))
            if (vence - data).days >= self.dias_minimos_vencimento:
                return vence
            ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)


class Contador(Modelo):
    """Numeração e ponta do encadeamento de Eventos. Sempre lido com trava."""

    empresa = models.OneToOneField(Empresa, models.PROTECT, related_name="contador")
    ultimo_fiado = models.PositiveIntegerField(default=0)
    ultima_baixa = models.PositiveIntegerField(default=0)
    ultimo_evento = models.PositiveIntegerField(default=0)
    ultimo_codigo = models.CharField(max_length=64, blank=True)

    @classmethod
    def travar(cls, empresa):
        return cls.objects.select_for_update().get(empresa=empresa)


class Membro(Modelo):
    class Papel(models.TextChoices):
        ATENDENTE = "atendente", "Atendente"
        GERENTE = "gerente", "Gerente"
        DONO = "dono", "Dono"

    empresa = models.ForeignKey(Empresa, models.PROTECT, related_name="membros")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="membros")
    papel = models.CharField(max_length=10, choices=Papel, default=Papel.ATENDENTE)
    ativo = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["empresa", "usuario"], name="membro_unico"),
        ]

    def __str__(self):
        return self.usuario.nome

    @property
    def e_dono(self):
        return self.papel == self.Papel.DONO

    @property
    def e_gerente(self):
        """Gerente ou acima."""
        return self.papel in (self.Papel.GERENTE, self.Papel.DONO)
