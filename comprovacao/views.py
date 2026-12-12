from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from comprovacao.models import Comprovante
from comprovacao.servicos import enviar_comprovante, replicar, responder, selo_do_fiado
from empresas.acesso import acesso, origem, tentar
from fiados.models import Fiado
from fiados.servicos import saldo_devedor


@never_cache
def publico(request, token):
    """Página do Cliente, sem login. Quem tem o link é quem recebeu o WhatsApp."""
    c = (Comprovante.objects.select_related("fiado__cliente", "fiado__empresa",
                                            "fiado__cancelamento", "fiado__retirado_por")
         .filter(token=token).first())
    if c is None:
        raise Http404
    if request.method == "POST":
        tentar(request, "Resposta registrada. Obrigado.", responder, token,
               request.POST.get("tipo", ""), request.POST.get("motivo", ""), origem(request))
        return redirect("comprovante", token)
    resposta = render(request, "comprovacao/publico.html", {
        "c": c, "fiado": c.fiado, "empresa": c.fiado.empresa, "cliente": c.fiado.cliente,
        "situacao": c.situacao, "ultima": c.ultima_resposta, "selo": selo_do_fiado(c.fiado),
        "deve": saldo_devedor(c.fiado.cliente), "membro": None})
    resposta["X-Robots-Tag"] = "noindex, nofollow"
    return resposta


def _fiado(request, pk):
    return get_object_or_404(Fiado.objects.select_related("cliente", "empresa__config"),
                             pk=pk, empresa=request.membro.empresa)


@acesso()
@require_POST
def enviar(request, pk):
    tentar(request, "Comprovante na fila de envio.", enviar_comprovante, _fiado(request, pk),
           request.membro)
    return redirect("fiado", pk)


@acesso("gerente")
@require_POST
def responder_contestacao(request, pk):
    tentar(request, "Resposta enviada ao cliente.", replicar, _fiado(request, pk),
           request.POST.get("texto", ""), request.membro, origem(request))
    return redirect("fiado", pk)
