"""Avisos que a Meta manda: entregue, lida, falhou e modelo aprovado."""
import datetime as dt
import hashlib
import hmac
import json

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse, HttpResponseForbidden
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from mensageria.models import ContaWhatsApp, Mensagem
from mensageria.oficial import explicar


def _igual(a, b):
    return hmac.compare_digest(a.encode(), b.encode())


@csrf_exempt
@require_http_methods(["GET", "POST"])
def webhook(request):
    if request.method == "GET":  # a Meta confere se o endereço é nosso
        senha = settings.META_SENHA_WEBHOOK
        if (senha and request.GET.get("hub.mode") == "subscribe"
                and _igual(request.GET.get("hub.verify_token", ""), senha)):
            return HttpResponse(request.GET.get("hub.challenge", ""), content_type="text/plain")
        return HttpResponseForbidden()
    segredo = settings.META_SEGREDO_APP
    assinatura = "sha256=" + hmac.new(segredo.encode(), request.body, hashlib.sha256).hexdigest()
    if not segredo or not _igual(request.headers.get("X-Hub-Signature-256", ""), assinatura):
        return HttpResponseForbidden()
    for entrada in json.loads(request.body).get("entry", []):
        for mudanca in entrada.get("changes", []):
            valor = mudanca.get("value", {})
            if mudanca.get("field") == "messages":
                numero = valor.get("metadata", {}).get("phone_number_id", "")
                for estado in valor.get("statuses", []):
                    _atualizar_mensagem(numero, estado)
            elif mudanca.get("field") == "message_template_status_update":
                _atualizar_modelo(entrada.get("id", ""), valor)
    return HttpResponse()


@transaction.atomic
def _atualizar_mensagem(numero, estado):
    """A Meta pode repetir avisos ou mandar fora de ordem: só avança, nunca volta."""
    m = (Mensagem.objects.select_for_update(of=["self"])
         .filter(provedor_id=estado.get("id", ""), empresa__whatsapp__telefone_id=numero)
         .exclude(provedor_id="").first())
    if m is None:
        return
    quando = dt.datetime.fromtimestamp(int(estado["timestamp"]), dt.UTC)
    situacao = estado.get("status")
    if situacao in ("delivered", "read", "played"):
        m.entregue_em = m.entregue_em or quando
        if situacao != "delivered":
            m.lida_em = m.lida_em or quando
    elif situacao == "failed" and not m.entregue_em:
        erro = (estado.get("errors") or [{}])[0]
        m.situacao = Mensagem.Situacao.FALHOU
        m.erro = explicar(erro.get("code"), erro.get("title", ""))[:200]
    m.save()


@transaction.atomic
def _atualizar_modelo(conta_id, valor):
    for conta in ContaWhatsApp.objects.select_for_update().filter(conta_id=conta_id):
        conta.modelos[str(valor.get("message_template_name"))] = str(valor.get("event"))
        conta.save()
