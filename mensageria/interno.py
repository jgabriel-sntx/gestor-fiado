"""Onde a ponte do WhatsApp guarda as sessões. Só atende este computador, com senha."""
import base64
import hashlib
import hmac
import zlib

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.http import Http404, HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from empresas.models import Empresa
from mensageria import fila
from mensageria.models import Mensagem, SessaoWhatsApp


def _cofre():
    # Trocar SECRET_KEY invalida as sessões: as lojas leem o QR code de novo.
    chave = hashlib.sha256(b"sessao-whatsapp:" + settings.SECRET_KEY.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(chave))


def _conferir(request):
    """De fora, este endereço parece não existir."""
    veio_da_internet = bool(settings.IP_HEADER) and settings.IP_HEADER in request.META
    senha = request.headers.get("Authorization", "").encode()
    certa = f"Bearer {settings.WHATSAPP_TOKEN}".encode()
    if veio_da_internet or not settings.WHATSAPP_TOKEN or not hmac.compare_digest(senha, certa):
        raise Http404


@csrf_exempt
def sessoes(request):
    _conferir(request)
    ids = SessaoWhatsApp.objects.values_list("empresa", flat=True)
    return JsonResponse({"lojas": [str(i) for i in ids]})


@csrf_exempt
def sessao(request, pk):
    _conferir(request)
    atual = SessaoWhatsApp.objects.filter(empresa=pk)
    if request.method == "DELETE":
        atual.delete()
        return HttpResponse(status=204)
    if request.method == "PUT":
        if not Empresa.objects.filter(pk=pk).exists():
            raise Http404
        dados = _cofre().encrypt(zlib.compress(request.body))
        SessaoWhatsApp.objects.update_or_create(empresa_id=pk, defaults={"dados": dados})
        if "abriu" in request.GET:
            # A loja reconectou: o que estava esperando pode sair agora.
            Mensagem.objects.filter(empresa=pk, situacao=Mensagem.Situacao.PENDENTE).update(
                proxima_em=timezone.now())
            fila.novidade.set()
        return HttpResponse(status=204)
    try:
        dados = _cofre().decrypt(bytes(atual.get().dados))
    except (SessaoWhatsApp.DoesNotExist, InvalidToken):
        raise Http404 from None
    return HttpResponse(zlib.decompress(dados), content_type="application/json")
