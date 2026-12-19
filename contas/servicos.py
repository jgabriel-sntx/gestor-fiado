"""Confirmação de acesso por e-mail.

O dono confirma um código ao entrar em aparelho novo. O primeiro código também
confirma que o e-mail é dele.
"""
import datetime as dt
import logging
import secrets

from django.conf import settings
from django.core import signing
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from config.base import RegraVioladaError
from contas.models import CodigoEmail, Usuario

VALIDADE = dt.timedelta(minutes=10)
ESPERA = dt.timedelta(seconds=60)
MAX_TENTATIVAS, MAX_POR_DIA = 5, 10
COOKIE, DIAS_CONFIAVEL = "aparelho", 30
log = logging.getLogger(__name__)


def email_em_teste():
    return settings.DEBUG and settings.EMAIL_BACKEND.endswith(("console.EmailBackend",
                                                              "locmem.EmailBackend"))


def precisa_confirmar(usuario):
    """Dono de loja e administrador da plataforma confirmam por e-mail."""
    return usuario.is_staff or usuario.membros.filter(papel="dono", ativo=True).exists()


def _resumo(usuario, codigo):
    return salted_hmac("codigo-email", f"{usuario.pk}:{codigo}", algorithm="sha256").hexdigest()


def enviar_codigo(usuario):
    agora = timezone.now()
    with transaction.atomic():
        Usuario.objects.select_for_update().get(pk=usuario.pk)
        recentes = usuario.codigos.filter(criado_em__gt=agora - dt.timedelta(days=1))
        if recentes.filter(criado_em__gt=agora - ESPERA, usado_em=None).exists():
            raise RegraVioladaError("Aguarde um minuto para pedir outro código.")
        if recentes.count() >= MAX_POR_DIA:
            raise RegraVioladaError("Limite de códigos por dia atingido. Tente amanhã.")
        codigo = f"{secrets.randbelow(10**6):06d}"
        registro = CodigoEmail.objects.create(
            usuario=usuario, resumo=_resumo(usuario, codigo), expira_em=agora + VALIDADE)
    try:
        send_mail("Seu código de acesso ao Gestor de Fiado",
                  f"Olá, {usuario.nome}.\n\nSeu código de acesso é {codigo}. Ele vale por 10 "
                  "minutos.\n\nSe não foi você, alguém sabe a sua senha. Troque-a agora em "
                  f"{settings.SITE_URL}/senha/esqueci/\n", None, [usuario.email])
    except OSError as erro:
        registro.delete()
        log.exception("Falha ao enviar o código por e-mail")
        raise RegraVioladaError("Não foi possível enviar o e-mail. Tente de novo.") from erro
    return codigo


def conferir_codigo(usuario, codigo):
    erro = None
    with transaction.atomic():
        Usuario.objects.select_for_update().get(pk=usuario.pk)
        atual = usuario.codigos.first()
        if (atual is None or atual.usado_em or atual.expira_em < timezone.now()
                or atual.tentativas >= MAX_TENTATIVAS):
            erro = "Esse código não vale mais. Peça outro."
        elif not constant_time_compare(atual.resumo, _resumo(usuario, codigo.strip())):
            atual.tentativas += 1
            atual.save()
            erro = "Código incorreto."
        else:
            atual.usado_em = timezone.now()
            atual.save()
            if not usuario.email_confirmado_em:
                usuario.email_confirmado_em = timezone.now()
                usuario.save(update_fields=["email_confirmado_em"])
    if erro:
        raise RegraVioladaError(erro)


def avisar_acesso(usuario, ip, aparelho):
    """Aviso de acesso em aparelho novo. Falhar aqui não impede a entrada."""
    try:
        send_mail("Novo acesso à sua conta no Gestor de Fiado",
                  f"Olá, {usuario.nome}.\n\nSua conta foi acessada em "
                  f"{timezone.localtime():%d/%m/%Y às %H:%M}.\nIP: {ip}\nAparelho: {aparelho[:150]}"
                  "\n\nSe foi você, ignore este aviso. Se não foi, troque a senha em "
                  f"{settings.SITE_URL}/senha/esqueci/\n", None, [usuario.email])
    except OSError:
        log.exception("Falha ao enviar o aviso de acesso")


def _marca(usuario):
    # Inclui a senha atual: trocar a senha esquece todos os aparelhos.
    return salted_hmac("aparelho", f"{usuario.pk}:{usuario.password}",
                       algorithm="sha256").hexdigest()


def lembrar_aparelho(resposta, usuario):
    resposta.set_cookie(
        COOKIE, signing.dumps(_marca(usuario), salt="aparelho"), max_age=DIAS_CONFIAVEL * 86400,
        httponly=True, samesite="Lax", secure=settings.SESSION_COOKIE_SECURE)


def aparelho_conhecido(request, usuario):
    try:
        marca = signing.loads(request.COOKIES.get(COOKIE, ""), salt="aparelho",
                              max_age=DIAS_CONFIAVEL * 86400)
    except signing.BadSignature:
        return False
    return constant_time_compare(marca, _marca(usuario))
