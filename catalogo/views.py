from django import forms
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from catalogo.models import Produto, normalizar
from catalogo.servicos import juntar
from config.formatos import decimal_br
from empresas.acesso import acesso, origem, tentar
from empresas.servicos import salvar_com_evento


class ProdutoForm(forms.ModelForm):
    class Meta:
        model = Produto
        fields = ["nome", "unidade", "preco", "codigo_barras"]
        localized_fields = ["preco"]
        help_texts = {"codigo_barras": "Clique aqui e passe o leitor, se tiver um."}

    def clean(self):
        dados = super().clean()
        outros = Produto.objects.filter(empresa=self.instance.empresa, ativo=True).exclude(
            pk=self.instance.pk)
        if outros.filter(nome_normalizado=normalizar(dados.get("nome", ""))).exists():
            self.add_error("nome", "Já existe um produto com este nome.")
        codigo = dados.get("codigo_barras")
        if codigo and outros.filter(codigo_barras=codigo).exists():
            self.add_error("codigo_barras", "Outro produto já usa este código.")
        if (dados.get("preco") or 1) <= 0:
            self.add_error("preco", "O preço deve ser maior que zero.")
        return dados


@acesso()
def lista(request):
    busca, novos = request.GET.get("q", "").strip(), "novos" in request.GET
    base = Produto.objects.filter(empresa=request.membro.empresa, ativo=True)
    a_revisar = base.filter(origem=Produto.Origem.AUTOMATICO, revisado_em=None)
    produtos = a_revisar if novos else base
    if busca:
        produtos = produtos.filter(
            Q(nome_normalizado__contains=normalizar(busca)) | Q(codigo_barras=busca))
    return render(request, "catalogo/lista.html", {
        "pagina": Paginator(produtos, 50).get_page(request.GET.get("pagina")),
        "busca": busca, "novos": novos, "total_novos": a_revisar.count()})


@acesso("gerente")
def editar(request, pk=None):
    empresa = request.membro.empresa
    produto = (get_object_or_404(Produto, pk=pk, empresa=empresa, ativo=True) if pk
               else Produto(empresa=empresa))
    form = ProdutoForm(request.POST or None, instance=produto)
    if request.method == "POST" and form.is_valid():
        produto.revisado_em = timezone.now()
        if tentar(request, "Produto salvo.", salvar_com_evento, produto, request.membro,
                  list(form.fields), "PRODUTO_CADASTRADO", "PRODUTO_ALTERADO", origem(request)):
            return redirect("produtos")
    outros = Produto.objects.filter(empresa=empresa, ativo=True).exclude(pk=produto.pk)
    return render(request, "catalogo/editar.html",
                  {"form": form, "produto": produto, "novo": not pk, "outros": outros})


@acesso("gerente")
@require_POST
def juntar_produto(request, pk):
    base = Produto.objects.filter(empresa=request.membro.empresa, ativo=True)
    repetido = get_object_or_404(base, pk=pk)
    principal = get_object_or_404(base, nome_normalizado=normalizar(request.POST.get("principal", "")))
    tentar(request, f"{repetido} foi juntado a {principal}.", juntar, repetido, principal,
           request.membro, origem(request))
    return redirect("produtos")


@acesso()
def sugestoes(request):
    """Primeiro o que o cliente costuma levar, depois o mais usado na loja."""
    q = request.GET.get("q", "").strip()
    if len(q) < 2:
        return JsonResponse({"produtos": []})
    produtos = Produto.objects.filter(empresa=request.membro.empresa, ativo=True)
    exato = produtos.filter(codigo_barras=q).first()
    if not exato:
        for palavra in normalizar(q).split()[:6]:
            produtos = produtos.filter(nome_normalizado__contains=palavra)
        try:
            cliente = forms.UUIDField(required=False).clean(request.GET.get("cliente"))
        except forms.ValidationError:
            cliente = None
        produtos = produtos.annotate(
            do_cliente=Count("itens", filter=Q(itens__fiado__cliente=cliente)),
            na_loja=Count("itens")).order_by("-do_cliente", "-na_loja", "nome")[:8]
    return JsonResponse({"exato": bool(exato), "produtos": [
        {"nome": p.nome, "unidade": p.unidade, "preco": decimal_br(p.preco)}
        for p in ([exato] if exato else produtos)]})
