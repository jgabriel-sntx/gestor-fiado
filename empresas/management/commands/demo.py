"""Cria uma loja de teste com dados falsos. Só em desenvolvimento."""
import datetime as dt
import uuid

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from clientes.models import Cliente
from config.base import so_digitos
from contas.models import Usuario
from empresas.models import Empresa, Membro
from empresas.servicos import criar_empresa, salvar_com_evento
from fiados.servicos import registrar_baixa, registrar_fiado

EMAIL, EMAIL_ATENDENTE, SENHA = "teste@loja.test", "atendente@loja.test", "caderno-azul-77"
LOCAL = dict(cidade="Crato", uf="CE")

ARROZ = ("Arroz 5kg", "1", "un", "28,90")
FEIJAO = ("Feijão 1kg", "2", "un", "8,50")
CAFE = ("Café 500g", "1", "un", "15,00")
LEITE = ("Leite 1L", "6", "un", "5,49")
OLEO = ("Óleo de soja 900ml", "2", "un", "7,80")
CARNE = ("Carne moída", "1,500", "kg", "32,50")
QUEIJO = ("Mussarela", "0,350", "kg", "45,90")
PAO = ("Pão francês", "0,800", "kg", "16,00")
REFRI = ("Refrigerante 2L", "2", "un", "9,99")
SABAO = ("Sabão em pó 1kg", "1", "un", "13,50")


def cpf_falso(n):
    d = [int(c) for c in f"{n:09d}"]
    for _ in range(2):
        d.append(sum(v * (len(d) + 1 - i) for i, v in enumerate(d)) * 10 % 11 % 10)
    return "".join(map(str, d))


class Command(BaseCommand):
    help = __doc__

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("A loja de teste só roda com DEBUG=1.")
        if Usuario.objects.filter(email=EMAIL).exists():
            raise CommandError(f"A loja de teste já existe. Entre com {EMAIL}.")
        usuario = Usuario(nome="Dono Teste", email=EMAIL, email_confirmado_em=timezone.now())
        usuario.set_password(SENHA)
        self.dono = criar_empresa(Empresa(
            nome_fantasia="Mercadinho Teste", documento="11222333000181",
            telefone="5588999990000", logradouro="Av. Principal", numero="100",
            bairro="Centro", **LOCAL), usuario)
        atendente = Membro(empresa=self.dono.empresa, papel=Membro.Papel.ATENDENTE,
                           usuario=Usuario.objects.create_user(
                               EMAIL_ATENDENTE, SENHA, nome="Atendente Teste"))
        salvar_com_evento(atendente, self.dono, ["papel", "ativo"], "MEMBRO_INCLUIDO", "")

        self.dono.empresa.config.enviar_comprovantes = False  # dados antigos não viram mensagem
        maria = self.cliente(1, "Maria Souza", "Dona Maria", limite=400)
        self.vender(maria, 24, ARROZ, FEIJAO, QUEIJO)
        self.vender(maria, 7, CARNE, CAFE)
        self.receber(maria, 2, "50,00", forma="pix")
        maria.autorizados.create(nome="João Souza", parentesco="filho", limite_por_compra=50)

        self.cliente(2, "José Carlos da Silva", "Zé da moto", confirmado=False)

        ana = self.cliente(3, "Ana Paula Lima", "Paulinha")
        self.vender(ana, 3, LEITE, PAO)

        chico = self.cliente(4, "Francisco Alves", "Seu Chico")  # atraso acima de 30 dias
        self.vender(chico, 80, ARROZ, OLEO, SABAO)

        rita = self.cliente(5, "Rita Ferreira", limite=100)  # quase no limite
        self.vender(rita, 2, CARNE, ARROZ)

        pedro = self.cliente(6, "Pedro Henrique Rocha", "Pedrinho")  # quitado
        self.vender(pedro, 12, REFRI, PAO)
        self.receber(pedro, 1, "32,78", forma="dinheiro")

        lucia = self.cliente(7, "Lúcia Martins")  # dívida trazida do caderno
        registrar_fiado(membro=self.dono, cliente_id=lucia.pk, chave_envio=uuid.uuid4(),
                        valor="180,00", observacao="Caderno azul, página 12", saldo_inicial=True,
                        ocorrido_em=timezone.now() - dt.timedelta(days=20))
        self.receber(lucia, 1, "30,00", motivo="desconto")

        self.cliente(8, "Marcos Pereira", "Marcão", situacao=Cliente.Situacao.BLOQUEADO,
                     motivo_bloqueio="Pediu para suspender o fiado")
        self.stdout.write(f"Loja criada. Dono: {EMAIL}. Atendente: {EMAIL_ATENDENTE}. "
                          f"Senha dos dois: {SENHA}")

    def cliente(self, n, nome, apelido="", confirmado=True, **extra):
        c = Cliente(
            empresa=self.dono.empresa, criado_por=self.dono, nome=nome, apelido=apelido,
            cpf=so_digitos(cpf_falso(123456780 + n)), nascimento=dt.date(1970 + n, 3, 10),
            telefone=f"558890000000{n}", logradouro="Rua das Flores", numero=str(n * 10),
            bairro="Centro", telefone_confirmado_em=timezone.now() if confirmado else None,
            **LOCAL, **extra)
        return salvar_com_evento(c, self.dono, ["nome", "cpf", "telefone", "situacao"],
                                 "CLIENTE_CADASTRADO", "CLIENTE_ALTERADO")

    def vender(self, cliente, dias, *itens):
        campos = ("descricao", "quantidade", "unidade", "preco")
        registrar_fiado(membro=self.dono, cliente_id=cliente.pk, chave_envio=uuid.uuid4(),
                        ocorrido_em=timezone.now() - dt.timedelta(days=dias),
                        itens=[dict(zip(campos, i)) for i in itens])

    def receber(self, cliente, dias, valor, **kw):
        registrar_baixa(membro=self.dono, cliente_id=cliente.pk, chave_envio=uuid.uuid4(),
                        ocorrido_em=timezone.now() - dt.timedelta(days=dias), valor=valor, **kw)
