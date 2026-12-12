from django.core.paginator import Paginator
from django.shortcuts import render

from auditoria.models import conferir
from empresas.acesso import acesso


@acesso("dono")
def lista(request):
    eventos = request.membro.empresa.eventos.select_related("membro__usuario")
    return render(request, "auditoria/lista.html", {
        "pagina": Paginator(eventos, 50).get_page(request.GET.get("pagina")),
        "conferiu": "conferir" in request.GET,
        "quebra": conferir(request.membro.empresa) if "conferir" in request.GET else None})
