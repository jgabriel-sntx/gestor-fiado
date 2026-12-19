"""Quem está usando, em qual Empresa e com qual papel."""
import ipaddress
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.utils import timezone

from config.base import RegraVioladaError
from empresas.models import Membro


class MembroMiddleware:
    """Coloca `request.membro`: a participação do usuário na Empresa escolhida."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.membro = None
        if request.user.is_authenticated:
            membros = (Membro.objects.filter(usuario=request.user, ativo=True)
                       .select_related("empresa__config", "usuario").order_by("id"))
            escolhida = request.session.get("empresa_id")
            request.membro = (
                (membros.filter(empresa=escolhida).first() if escolhida else None)
                or membros.first())
        if request.membro:
            with timezone.override(request.membro.empresa.fuso):
                return self.get_response(request)
        return self.get_response(request)


def acesso(papel=None):
    """Exige login e participação ativa. `papel`: "gerente" (ou acima) ou "dono"."""
    def decorar(view):
        @wraps(view)
        @login_required
        def interna(request, *args, **kwargs):
            m = request.membro
            if m is None:
                return render(request, "empresas/sem_empresa.html",
                              status=200 if request.user.is_staff else 403)
            if (papel == "gerente" and not m.e_gerente) or (papel == "dono" and not m.e_dono):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return interna
    return decorar


def ip_do_visitante(request):
    """IP real, ou None se o valor não for um endereço válido."""
    valor = request.META.get(settings.IP_HEADER or "REMOTE_ADDR", "").strip()
    try:
        return str(ipaddress.ip_address(valor))
    except ValueError:
        return None


def origem(request):
    return {"ip": ip_do_visitante(request),
            "aparelho": request.META.get("HTTP_USER_AGENT", "")}


def tentar(request, sucesso, f, *args, **kwargs):
    """Executa uma ação e traduz regra violada em aviso na tela."""
    try:
        resultado = f(*args, **kwargs)
    except RegraVioladaError as erro:
        messages.error(request, str(erro))
        return None
    if sucesso:
        messages.success(request, sucesso)
    return resultado


def contexto(request):
    """Dados do menu, em toda tela."""
    membro = getattr(request, "membro", None)
    if membro is None:
        return {}
    return {"membro": membro, "minhas_lojas": Membro.objects.filter(
        usuario=request.user, ativo=True).select_related("empresa")}
