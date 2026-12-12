import hashlib
import time

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth import views as auth
from django.core.cache import cache
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

from config.base import RegraVioladaError
from contas import servicos
from contas.models import Usuario
from empresas.acesso import ip_do_visitante, origem

PENDENTE = "entrada_pendente"
VALIDADE_PENDENTE = 15 * 60
JANELA, MAX_POR_CONTA, MAX_POR_IP = 15 * 60, 10, 50


def pedir_codigo(request, usuario, destino=""):
    """A senha está certa. Falta o código do e-mail; até lá, ninguém está logado."""
    request.session.cycle_key()
    request.session[PENDENTE] = {"id": str(usuario.pk), "em": time.time(), "next": destino}
    _enviar(request, usuario)
    return redirect("entrar_codigo")


def _enviar(request, usuario):
    try:
        codigo = servicos.enviar_codigo(usuario)
    except RegraVioladaError as erro:
        messages.error(request, str(erro))
        return
    # O código só aparece para quem está neste computador, nunca por um túnel público.
    local = request.get_host().split(":")[0] in ("localhost", "127.0.0.1", "testserver")
    if servicos.email_em_teste() and local:
        messages.warning(request, f"Modo de teste, nenhum e-mail foi enviado. Código: {codigo}")


class Entrar(auth.LoginView):
    template_name = "contas/entrar.html"
    redirect_authenticated_user = True

    def _chaves(self):
        ip = ip_do_visitante(self.request) or ""
        email = self.request.POST.get("username", "").strip().lower()[:254]
        return {f"entrar:{hash_seguro(ip + email)}": MAX_POR_CONTA,
                f"entrar:{hash_seguro(ip)}": MAX_POR_IP}

    def post(self, request, *args, **kwargs):
        if any(cache.get(k, 0) >= limite for k, limite in self._chaves().items()):
            messages.error(request, "Muitas tentativas. Espere 15 minutos ou recupere a senha.")
            return redirect("entrar")
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        for chave in self._chaves():
            cache.add(chave, 0, JANELA)
            cache.incr(chave)
        return super().form_invalid(form)

    def form_valid(self, form):
        usuario = form.get_user()
        if (servicos.precisa_confirmar(usuario)
                and not servicos.aparelho_conhecido(self.request, usuario)):
            return pedir_codigo(self.request, usuario, self.get_redirect_url())
        return super().form_valid(form)


def hash_seguro(texto):
    return hashlib.sha256(texto.encode()).hexdigest()


def entrar_codigo(request):
    pendente = request.session.get(PENDENTE)
    if not pendente or time.time() - pendente["em"] > VALIDADE_PENDENTE:
        request.session.pop(PENDENTE, None)
        return redirect("entrar")
    usuario = Usuario.objects.filter(pk=pendente["id"], is_active=True).first()
    if usuario is None:
        return redirect("entrar")
    if request.method == "POST":
        if "reenviar" in request.POST:
            _enviar(request, usuario)
            return redirect("entrar_codigo")
        try:
            servicos.conferir_codigo(usuario, request.POST.get("codigo", ""))
        except RegraVioladaError as erro:
            messages.error(request, str(erro))
            return redirect("entrar_codigo")
        del request.session[PENDENTE]
        login(request, usuario)
        o = origem(request)
        servicos.avisar_acesso(usuario, o["ip"], o["aparelho"])
        destino = pendente["next"]
        if not url_has_allowed_host_and_scheme(destino, {request.get_host()}, request.is_secure()):
            destino = reverse("painel")
        resposta = redirect(destino)
        if "lembrar" in request.POST:
            servicos.lembrar_aparelho(resposta, usuario)
        return resposta
    nome, _, dominio = usuario.email.partition("@")
    return render(request, "contas/codigo.html", {"email": f"{nome[:2]}***@{dominio}"})
