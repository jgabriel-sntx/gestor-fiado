from django.db import models
from django.utils import timezone

from clientes.models import Cliente
from config.base import Modelo
from empresas.models import Empresa


class ContaWhatsApp(Modelo):
    """O número da loja na API oficial. A chave de acesso fica no .env, nunca aqui."""

    empresa = models.OneToOneField(Empresa, models.PROTECT, related_name="whatsapp")
    telefone_id = models.CharField(max_length=30, unique=True)
    conta_id = models.CharField(max_length=30)
    numero = models.CharField(max_length=30, blank=True)
    nome = models.CharField(max_length=120, blank=True)
    modelos = models.JSONField(default=dict)  # nome do modelo: situação na Meta
    conectada_em = models.DateTimeField(auto_now_add=True)

    @property
    def modelos_aprovados(self):
        return sum(s in ("APPROVED", "REINSTATED") for s in self.modelos.values())


class SessaoWhatsApp(Modelo):
    """Sessão do Baileys. Dá acesso ao WhatsApp da loja, por isso fica criptografada."""

    empresa = models.OneToOneField(Empresa, models.PROTECT, related_name="sessao_whatsapp")
    dados = models.BinaryField()
    atualizada_em = models.DateTimeField(auto_now=True)


class Mensagem(Modelo):
    class Tipo(models.TextChoices):
        COMPROVANTE = "comprovante", "Comprovante"
        RECEBIMENTO = "recebimento", "Aviso de baixa"
        CORRECAO = "correcao", "Aviso de correção"
        COBRANCA = "cobranca", "Cobrança"

    class Situacao(models.TextChoices):
        PENDENTE = "pendente", "Na fila"
        ENVIANDO = "enviando", "Enviando"
        ENVIADA = "enviada", "Enviada"
        FALHOU = "falhou", "Falhou"
        CANCELADA = "cancelada", "Cancelada"

    empresa = models.ForeignKey(Empresa, models.PROTECT, related_name="mensagens")
    cliente = models.ForeignKey(Cliente, models.PROTECT, related_name="mensagens")
    tipo = models.CharField(max_length=12, choices=Tipo)
    telefone = models.CharField(max_length=13, blank=True)
    texto = models.TextField()
    # O mesmo conteúdo no formato da API oficial.
    modelo = models.CharField(max_length=40, default="")
    parametros = models.JSONField(default=list)
    botao = models.CharField(max_length=60, blank=True)
    provedor_id = models.CharField(max_length=200, blank=True, db_index=True)
    # Impede repetir: no máximo uma cobrança por Cliente por dia.
    chave = models.CharField(max_length=80, unique=True, null=True)
    situacao = models.CharField(max_length=10, choices=Situacao, default=Situacao.PENDENTE)
    tentativas = models.PositiveSmallIntegerField(default=0)
    proxima_em = models.DateTimeField(default=timezone.now)
    erro = models.CharField(max_length=200, blank=True)
    criada_em = models.DateTimeField(auto_now_add=True)
    enviada_em = models.DateTimeField(null=True)
    entregue_em = models.DateTimeField(null=True)
    lida_em = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-criada_em"]
        indexes = [models.Index(fields=["situacao", "proxima_em"], name="mensagem_fila")]

    @property
    def situacao_visivel(self):
        if self.situacao == self.Situacao.ENVIADA:
            return "Lida" if self.lida_em else "Entregue" if self.entregue_em else "Enviada"
        return self.get_situacao_display()
