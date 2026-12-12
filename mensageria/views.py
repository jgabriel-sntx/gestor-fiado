from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from empresas.acesso import acesso, origem, tentar
from mensageria import em_teste, usa_baileys, usa_oficial
from mensageria import baileys
from mensageria.fila import reenviar
from mensageria.modelos import MODELOS
from mensageria.models import ContaWhatsApp, Mensagem
from mensageria.servicos import conectar, desconectar


@acesso("gerente")
def lista(request):
    filtro = request.GET.get("filtro", "")
    mensagens = request.membro.empresa.mensagens.select_related("cliente")
    if filtro in Mensagem.Situacao.values:
        mensagens = mensagens.filter(situacao=filtro)
    if em_teste():
        conexao = "Modo de teste, nada é enviado"
    elif usa_oficial():
        conta = ContaWhatsApp.objects.filter(empresa=request.membro.empresa).first()
        conexao = (f"{conta.numero}, {conta.modelos_aprovados} de {len(MODELOS) + 1} modelos "
                   "aprovados" if conta else "Esta loja ainda não conectou um número")
    elif usa_baileys():
        conexao = baileys.estado(request.membro.empresa)["rotulo"]
    else:
        conexao = "Não configurado"
    return render(request, "mensageria/lista.html", {
        "pagina": Paginator(mensagens, 50).get_page(request.GET.get("pagina")),
        "filtro": filtro, "conexao": conexao,
        "filtros": [("", "Todas"), ("pendente", "Na fila"), ("enviada", "Enviadas"),
                    ("falhou", "Falharam")]})


@acesso("gerente")
@require_POST
def tentar_de_novo(request, pk):
    get_object_or_404(Mensagem, pk=pk, empresa=request.membro.empresa)
    tentar(request, "Mensagem de volta à fila.", reenviar, pk, request.membro)
    return redirect("mensagens")


@acesso("dono")
@never_cache
def conexao(request):
    empresa = request.membro.empresa
    if request.method == "POST" and usa_baileys():
        acao = {"conectar": conectar, "desconectar": desconectar}.get(request.POST.get("acao"))
        if acao:
            tentar(request, None, acao, request.membro, origem(request))
        return redirect("whatsapp_conexao")
    if usa_baileys():
        dados = {"modo": "baileys", "e": baileys.estado(empresa)}
    elif usa_oficial():
        dados = {"modo": "oficial", "conta": ContaWhatsApp.objects.filter(empresa=empresa).first()}
    else:
        dados = {"modo": "teste"}
    return render(request, "mensageria/conexao.html", dados)


@acesso("dono")
@never_cache
def conexao_estado(request):
    return JsonResponse(baileys.estado(request.membro.empresa))
