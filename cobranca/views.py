from django import forms
from django.contrib import messages
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from clientes.views import buscar_cliente
from cobranca.servicos import cobrar_agora, registrar_promessa
from empresas.acesso import acesso, origem, tentar


@acesso("gerente")
@require_POST
def cobrar(request, pk):
    tentar(request, "Cobrança na fila de envio.", cobrar_agora, buscar_cliente(request, pk),
           request.membro)
    return redirect("cliente", pk)


@acesso()
@require_POST
def prometer(request, pk):
    cliente = buscar_cliente(request, pk)
    try:
        data = forms.DateField().clean(request.POST.get("data"))
    except forms.ValidationError:
        messages.error(request, "Informe a data prometida.")
    else:
        tentar(request, "Promessa registrada. Os lembretes esperam até lá.", registrar_promessa,
               cliente, data, request.membro, origem(request))
    return redirect("cliente", pk)
