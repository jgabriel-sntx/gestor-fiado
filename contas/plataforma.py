"""Administrador da plataforma: criado a partir de ADMIN_EMAIL, ao ligar."""
import secrets

from django.conf import settings
from django.contrib import admin
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import urlencode

from contas.models import Usuario


def garantir_administrador():
    """Cria o administrador, ou devolve o acesso a ele. A senha nunca passa pelo Render:
    nasce aleatória e o dono define a dele pelo "Esqueci a senha"."""
    email = settings.ADMIN_EMAIL.strip().lower()
    if not email:
        return None
    usuario = Usuario.objects.filter(email=email).first()
    if usuario is None:
        usuario = Usuario(email=email, nome="Administrador")
        usuario.set_password(secrets.token_urlsafe(32))
    usuario.is_staff = usuario.is_superuser = usuario.is_active = True
    usuario.save()
    return usuario


def entrar_pelo_sistema(request, extra_context=None):
    """O admin usa o login do sistema, que pede o código por e-mail."""
    destino = request.GET.get("next") or reverse("admin:index")
    return redirect(f"{reverse('entrar')}?{urlencode({'next': destino})}")


admin.site.login = entrar_pelo_sistema
