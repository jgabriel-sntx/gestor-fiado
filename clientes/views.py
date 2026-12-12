from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import DecimalField, OuterRef, Q, Subquery, Sum
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from clientes.forms import AutorizadoForm, ClienteForm
from clientes.models import Autorizado, Cliente
from clientes.servicos import confirmar_codigo, enviar_codigo
from cobranca.servicos import promessa_ativa
from config.base import so_digitos
from empresas.acesso import acesso, origem, tentar
from empresas.servicos import salvar_com_evento
from fiados.models import ZERO, Parcela
from fiados.servicos import saldo_devedor, saldo_vencido
from mensageria import em_teste


def com_dividas(clientes, hoje):
    def soma(**filtro):
        linhas = (Parcela.objects.com_saldo().filter(fiado__cliente=OuterRef("pk"), **filtro)
                  .order_by().values("fiado__cliente").annotate(s=Sum("saldo")).values("s"))
        return Coalesce(Subquery(
            linhas, output_field=DecimalField(max_digits=14, decimal_places=2)), ZERO)
    return clientes.annotate(deve=soma(), vencido=soma(vencimento__lt=hoje))


def buscar_cliente(request, pk):
    return get_object_or_404(Cliente.objects.select_related("empresa__config"),
                             pk=pk, empresa=request.membro.empresa)


@acesso()
def lista(request):
    empresa = request.membro.empresa
    busca, filtro = request.GET.get("q", "").strip(), request.GET.get("filtro", "")
    clientes = com_dividas(empresa.clientes.all(), empresa.hoje())
    if busca:
        condicao = Q(nome__icontains=busca) | Q(apelido__icontains=busca)
        if len(numeros := so_digitos(busca)) >= 3:
            condicao |= Q(telefone__contains=numeros) | Q(cpf__startswith=numeros)
        clientes = clientes.filter(condicao)
    if filtro == "arquivados":
        clientes = clientes.filter(situacao=Cliente.Situacao.ARQUIVADO)
    else:
        clientes = clientes.exclude(situacao=Cliente.Situacao.ARQUIVADO)
        if filtro == "devendo":
            clientes = clientes.filter(deve__gt=0).order_by("-deve")
        elif filtro == "vencidos":
            clientes = clientes.filter(vencido__gt=0).order_by("-vencido")
    pagina = Paginator(clientes, 50).get_page(request.GET.get("pagina"))
    return render(request, "clientes/lista.html", {
        "pagina": pagina, "busca": busca, "filtro": filtro,
        "filtros": [("", "Todos"), ("devendo", "Devendo"), ("vencidos", "Vencidos"),
                    ("arquivados", "Arquivados")]})


def _extrato(cliente):
    linhas = [dict(quando=f.ocorrido_em, fiado=f, efeito=0 if f.cancelado else f.total)
              for f in cliente.fiados.select_related("cancelamento", "empresa")
              .prefetch_related("itens", "comprovante__respostas__replica")]
    linhas += [dict(quando=b.ocorrido_em, baixa=b, efeito=0 if b.estornada else -b.valor)
               for b in cliente.baixas.select_related("estorno")]
    linhas.sort(key=lambda x: x["quando"])
    saldo = 0
    for linha in linhas:
        saldo += linha["efeito"]
        linha["saldo"] = saldo
    return linhas[::-1]


@acesso()
def ficha(request, pk):
    cliente = buscar_cliente(request, pk)
    deve = saldo_devedor(cliente)
    return render(request, "clientes/ficha.html", {
        "cliente": cliente, "deve": deve, "vencido": saldo_vencido(cliente),
        "livre": max(cliente.limite_efetivo - deve, 0), "extrato": _extrato(cliente),
        "promessa": promessa_ativa(cliente),
        "ultima_cobranca": cliente.mensagens.filter(tipo="cobranca", situacao="enviada").first(),
        "autorizados": cliente.autorizados.order_by("-ativo", "nome"),
        "form_autorizado": AutorizadoForm()})


@acesso()
def editar(request, pk=None):
    membro = request.membro
    cliente = buscar_cliente(request, pk) if pk else Cliente(empresa=membro.empresa,
                                                             criado_por=membro)
    fone_antes = cliente.telefone
    form = ClienteForm(request.POST or None, instance=cliente, membro=membro)
    if request.method == "POST" and form.is_valid():
        if cliente.telefone != fone_antes:
            cliente.telefone_confirmado_em = None
        if tentar(request, "Cadastro salvo.", salvar_com_evento, cliente, membro,
                  list(form.fields), "CLIENTE_CADASTRADO", "CLIENTE_ALTERADO", origem(request)):
            return redirect("cliente" if cliente.telefone_confirmado_em else "confirmar",
                            cliente.pk)
    return render(request, "clientes/editar.html", {"form": form, "cliente": cliente, "novo": not pk})


@acesso()
def confirmar(request, pk):
    cliente = buscar_cliente(request, pk)
    if cliente.telefone_confirmado_em:
        return redirect("cliente", pk)
    if request.method == "POST":
        if "enviar" in request.POST:
            texto = tentar(request, None, enviar_codigo, cliente, request.membro)
            if texto and em_teste():
                messages.warning(request, f"Modo de teste, nada foi enviado. Mensagem: {texto}")
            elif texto:
                messages.success(request, "Código enviado. Peça ao cliente para informar.")
        elif tentar(request, "WhatsApp confirmado.", confirmar_codigo, cliente,
                    request.POST.get("codigo", ""), request.membro, origem(request)):
            return redirect("cliente", pk)
        return redirect("confirmar", pk)
    return render(request, "clientes/confirmar.html",
                  {"cliente": cliente, "enviado": cliente.codigos.filter(
                      telefone=cliente.telefone).exists()})


@acesso()
@require_POST
def autorizado_novo(request, pk):
    cliente = buscar_cliente(request, pk)
    form = AutorizadoForm(request.POST, instance=Autorizado(cliente=cliente))
    if form.is_valid():
        tentar(request, "Pessoa autorizada.", salvar_com_evento, form.instance, request.membro,
               list(form.fields), "AUTORIZADO_INCLUIDO", "AUTORIZADO_ALTERADO", origem(request))
    else:
        messages.error(request, "Confira o nome, a relação e o limite da pessoa autorizada.")
    return redirect("cliente", pk)


@acesso()
@require_POST
def autorizado_alternar(request, pk):
    autorizado = get_object_or_404(Autorizado, pk=pk, cliente__empresa=request.membro.empresa)
    autorizado.ativo = not autorizado.ativo
    tentar(request, "Autorização atualizada.", salvar_com_evento, autorizado, request.membro,
           ["nome", "ativo"], "AUTORIZADO_INCLUIDO", "AUTORIZADO_ALTERADO", origem(request))
    return redirect("cliente", autorizado.cliente_id)
