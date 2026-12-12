import datetime as dt
import uuid

from django.utils import timezone

from clientes.models import Cliente
from contas.models import Usuario
from empresas.models import Empresa, Membro
from empresas.servicos import criar_empresa
from fiados.servicos import registrar_baixa, registrar_fiado

SENHA = "caderno-azul-77"
ENDERECO = dict(logradouro="Rua das Flores", numero="10", bairro="Centro",
                cidade="Crato", uf="CE")


def nova_empresa(nome="Mercadinho A", email="dono@a.test"):
    usuario = Usuario(nome=f"Dono {nome}", email=email)
    usuario.set_password(SENHA)
    return criar_empresa(Empresa(nome_fantasia=nome, documento="11222333000181",
                                 telefone="5588999990000", **ENDERECO), usuario)


def novo_membro(empresa, papel, email):
    usuario = Usuario.objects.create_user(email, SENHA, nome=papel.title())
    return Membro.objects.create(empresa=empresa, usuario=usuario, papel=papel)


def novo_cliente(membro, cpf="52998224725", **kw):
    dados = dict(nome="Maria Souza", nascimento=dt.date(1980, 1, 1), telefone="5588988887777",
                 limite=400, telefone_confirmado_em=timezone.now(), **ENDERECO)
    return Cliente.objects.create(empresa=membro.empresa, criado_por=membro, cpf=cpf,
                                  **{**dados, **kw})


def item(preco="10,00", quantidade="1", descricao="Arroz 5kg", unidade="un"):
    return dict(descricao=descricao, quantidade=quantidade, unidade=unidade, preco=preco)


def vender(membro, cliente, preco="10,00", **kw):
    kw.setdefault("itens", [item(preco)])
    kw.setdefault("chave_envio", uuid.uuid4())
    return registrar_fiado(membro=membro, cliente_id=cliente.pk, **kw)


def receber(membro, cliente, valor, **kw):
    if "motivo" not in kw:
        kw.setdefault("forma", "pix")
    kw.setdefault("chave_envio", uuid.uuid4())
    return registrar_baixa(membro=membro, cliente_id=cliente.pk, valor=valor, **kw)
