from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from config.base import RegraVioladaError
from contas.views import pedir_codigo
from empresas.acesso import acesso, origem, tentar
from empresas.forms import ConfiguracaoForm, CriarContaForm, EmpresaForm, NovoMembroForm
from empresas.models import Membro
from empresas.servicos import alterar_membro, criar_empresa, salvar_com_evento


def inicio(request):
    """Apresentação para quem chega; o painel para quem já usa."""
    if request.user.is_authenticated:
        return redirect("painel")
    return render(request, "landing.html")


def criar_conta(request):
    if request.user.is_authenticated:
        return redirect("painel")
    form = CriarContaForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        dono = criar_empresa(form.save(commit=False), form.usuario, origem(request))
        messages.success(request, "Loja criada. Falta confirmar seu e-mail.")
        return pedir_codigo(request, dono.usuario, reverse("clientes"))
    return render(request, "empresas/criar_conta.html", {"form": form})


@acesso()
@require_POST
def trocar(request):
    minhas = {str(m.empresa_id) for m in Membro.objects.filter(usuario=request.user, ativo=True)}
    if request.POST.get("empresa") in minhas:
        request.session["empresa_id"] = request.POST["empresa"]
    return redirect("painel")


@acesso("dono")
def configuracoes(request):
    membro, qual = request.membro, request.POST.get("qual")
    empresa = type(membro.empresa).objects.get(pk=membro.empresa_id)
    f_empresa = EmpresaForm(request.POST if qual == "empresa" else None, instance=empresa,
                            prefix="e")
    f_config = ConfiguracaoForm(request.POST if qual == "config" else None,
                                instance=empresa.config, prefix="c")
    form, acao = (f_empresa, "EMPRESA_ALTERADA") if qual == "empresa" else (
        f_config, "CONFIGURACAO_ALTERADA")
    if request.method == "POST" and form.is_valid():
        if tentar(request, "Configurações salvas.", salvar_com_evento, form.instance, membro,
                  list(form.fields), acao, acao, origem(request)):
            return redirect("configuracoes")
    return render(request, "empresas/configuracoes.html",
                  {"f_empresa": f_empresa, "f_config": f_config})


@acesso("dono")
def equipe(request):
    form = NovoMembroForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        novo = Membro(empresa=request.membro.empresa, papel=form.cleaned_data["papel"])
        try:
            with transaction.atomic():
                form.usuario.save()
                novo.usuario = form.usuario
                salvar_com_evento(novo, request.membro, ["papel", "ativo"], "MEMBRO_INCLUIDO",
                                  "MEMBRO_ALTERADO", origem(request))
        except RegraVioladaError as erro:
            form.add_error(None, str(erro))
        else:
            messages.success(request, f"{novo} agora faz parte da equipe.")
            return redirect("equipe")
    membros = request.membro.empresa.membros.select_related("usuario").order_by("id")
    return render(request, "empresas/equipe.html",
                  {"form": form, "membros": membros, "papeis": Membro.Papel.choices})


@acesso("dono")
@require_POST
def membro_alterar(request, pk):
    alvo = get_object_or_404(Membro, pk=pk, empresa=request.membro.empresa)
    papel = request.POST.get("papel")
    if papel in Membro.Papel.values:
        tentar(request, "Equipe atualizada.", alterar_membro, alvo, papel=papel,
               ativo=request.POST.get("ativo") == "on", membro=request.membro,
               origem=origem(request))
    return redirect("equipe")
