from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth
from django.urls import path, reverse_lazy

from auditoria import views as auditoria
from catalogo import views as catalogo
from clientes import views as clientes
from cobranca import views as cobranca
from comprovacao import views as comprovacao
from contas import plataforma  # noqa: F401  (troca o login do admin)
from contas import views as contas
from empresas import views as empresas
from fiados import views as fiados
from mensageria import views as mensageria
from mensageria import interno
from mensageria.webhook import webhook

urlpatterns = [
    path("entrar/", contas.Entrar.as_view(), name="entrar"),
    path("entrar/codigo/", contas.entrar_codigo, name="entrar_codigo"),
    path("senha/esqueci/", auth.PasswordResetView.as_view(
        template_name="contas/esqueci.html", email_template_name="contas/esqueci_email.txt",
        subject_template_name="contas/esqueci_assunto.txt",
        success_url=reverse_lazy("senha_enviada")), name="senha_esqueci"),
    path("senha/enviada/", auth.PasswordResetDoneView.as_view(
        template_name="contas/enviada.html"), name="senha_enviada"),
    path("senha/nova/<uidb64>/<token>/", auth.PasswordResetConfirmView.as_view(
        template_name="contas/nova.html", success_url=reverse_lazy("entrar")), name="senha_nova"),
    path("sair/", auth.LogoutView.as_view(), name="sair"),
    path("senha/", auth.PasswordChangeView.as_view(
        template_name="contas/senha.html", success_url=reverse_lazy("painel")), name="senha"),
    path("criar-conta/", empresas.criar_conta, name="criar_conta"),

    path("", empresas.inicio, name="inicio"),
    path("painel/", fiados.painel, name="painel"),
    path("clientes/", clientes.lista, name="clientes"),
    path("clientes/novo/", clientes.editar, name="cliente_novo"),
    path("clientes/<uuid:pk>/", clientes.ficha, name="cliente"),
    path("clientes/<uuid:pk>/editar/", clientes.editar, name="cliente_editar"),
    path("clientes/<uuid:pk>/confirmar/", clientes.confirmar, name="confirmar"),
    path("clientes/<uuid:pk>/autorizados/", clientes.autorizado_novo, name="autorizado_novo"),
    path("autorizados/<uuid:pk>/alternar/", clientes.autorizado_alternar,
         name="autorizado_alternar"),

    path("clientes/<uuid:pk>/fiado/", fiados.novo, name="fiado_novo"),
    path("clientes/<uuid:pk>/saldo-inicial/", fiados.novo, {"saldo_inicial": True},
         name="saldo_inicial"),
    path("clientes/<uuid:pk>/receber/", fiados.receber, name="receber"),
    path("fiados/<uuid:pk>/", fiados.detalhe, name="fiado"),
    path("fiados/<uuid:pk>/cancelar/", fiados.cancelar, name="fiado_cancelar"),
    path("baixas/<uuid:pk>/estornar/", fiados.estornar, name="baixa_estornar"),

    path("c/<str:token>/", comprovacao.publico, name="comprovante"),
    path("fiados/<uuid:pk>/comprovante/", comprovacao.enviar, name="comprovante_enviar"),
    path("fiados/<uuid:pk>/responder/", comprovacao.responder_contestacao,
         name="contestacao_responder"),
    path("clientes/<uuid:pk>/cobrar/", cobranca.cobrar, name="cobrar"),
    path("clientes/<uuid:pk>/promessa/", cobranca.prometer, name="promessa"),
    path("whatsapp/", mensageria.conexao, name="whatsapp_conexao"),
    path("whatsapp/estado/", mensageria.conexao_estado, name="whatsapp_estado"),
    path("interno/whatsapp/", interno.sessoes),
    path("interno/whatsapp/<uuid:pk>/", interno.sessao),
    path("whatsapp/webhook/", webhook, name="whatsapp_webhook"),
    path("mensagens/", mensageria.lista, name="mensagens"),
    path("mensagens/<uuid:pk>/reenviar/", mensageria.tentar_de_novo, name="mensagem_reenviar"),

    path("produtos/", catalogo.lista, name="produtos"),
    path("produtos/novo/", catalogo.editar, name="produto_novo"),
    path("produtos/sugestoes/", catalogo.sugestoes, name="sugestoes"),
    path("produtos/<uuid:pk>/", catalogo.editar, name="produto"),
    path("produtos/<uuid:pk>/juntar/", catalogo.juntar_produto, name="produto_juntar"),

    path("equipe/", empresas.equipe, name="equipe"),
    path("equipe/<uuid:pk>/", empresas.membro_alterar, name="membro_alterar"),
    path("configuracoes/", empresas.configuracoes, name="configuracoes"),
    path("loja/trocar/", empresas.trocar, name="trocar_empresa"),
    path("auditoria/", auditoria.lista, name="auditoria"),
    path("exportar/<str:qual>/", fiados.exportar, name="exportar"),
]

if settings.ADMIN_CAMINHO:  # endereço que só o administrador conhece
    urlpatterns.append(path(f"{settings.ADMIN_CAMINHO}/", admin.site.urls))
