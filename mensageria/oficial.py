"""API oficial do WhatsApp (Cloud API da Meta). Cada loja usa o próprio número."""
import http.client
import json
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings

from mensageria import EnvioFalhouError
from mensageria.modelos import envio

# A Meta recusou sem enviar, e o motivo pode passar ou ser corrigido em até um dia.
TEMPORARIOS = {
    0: "A chave de acesso da Meta não vale mais.",
    190: "A chave de acesso da Meta expirou.",
    132001: "O modelo desta mensagem ainda não foi aprovado pela Meta.",
    132015: "A Meta pausou o modelo desta mensagem.",
    131056: "Muitas mensagens seguidas para este número.",
    **dict.fromkeys((4, 80007, 130429), "Limite de envio da Meta atingido."),
    **dict.fromkeys((1, 2, 131000, 131016, 133004), "A Meta está com instabilidade."),
}
DEFINITIVOS = {
    131026: "Este número não tem WhatsApp ou não pode receber a mensagem.",
    131030: "Este celular não está na lista de teste da Meta.",
    131042: "Há um problema com a forma de pagamento da loja na Meta.",
    131049: "A Meta escolheu não entregar esta mensagem.",
    130403: "O cliente bloqueou a loja no WhatsApp.",
    133010: "O número da loja ainda não foi registrado na Meta.",
}


class ErroMeta(Exception):
    def __init__(self, codigo, mensagem):
        super().__init__(mensagem)
        self.codigo = codigo


def explicar(codigo, mensagem=""):
    return TEMPORARIOS.get(codigo) or DEFINITIVOS.get(codigo) or (
        f"A Meta recusou (erro {codigo}). {mensagem}".strip())


def chamar(caminho, dados=None, *, consulta=None):
    """Chama a Graph API. ErroMeta: recusado. OSError ou ValueError: resultado incerto."""
    url = f"https://graph.facebook.com/{settings.META_VERSAO}/{caminho}"
    if consulta:
        url += "?" + urllib.parse.urlencode(consulta)
    pedido = urllib.request.Request(
        url, data=json.dumps(dados).encode() if dados is not None else None,
        headers={"Authorization": f"Bearer {settings.META_TOKEN}",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(pedido, timeout=20) as resposta:
            return json.load(resposta)
    except urllib.error.HTTPError as erro:
        detalhe = json.load(erro).get("error")
        if not isinstance(detalhe, dict):
            raise ValueError("resposta inesperada da Meta") from erro
        texto = detalhe.get("error_user_msg") or detalhe.get("message", "")
        raise ErroMeta(detalhe.get("code"), texto) from erro
    except http.client.HTTPException as erro:
        raise OSError("resposta cortada") from erro


class MensageiroOficial:
    def enviar(self, empresa, telefone, conteudo):
        from mensageria.models import ContaWhatsApp

        conta = ContaWhatsApp.objects.filter(empresa=empresa).first()
        if conta is None:
            raise EnvioFalhouError("Esta loja ainda não conectou o WhatsApp.", temporario=True)
        if not settings.META_TOKEN:
            raise EnvioFalhouError("Falta a chave de acesso da Meta.", temporario=True)
        try:
            resposta = chamar(f"{conta.telefone_id}/messages", {
                "messaging_product": "whatsapp", "recipient_type": "individual",
                "to": f"+{telefone}", "type": "template", "template": envio(conteudo)})
            return resposta["messages"][0]["id"]
        except ErroMeta as erro:
            raise EnvioFalhouError(explicar(erro.codigo, str(erro)),
                                   temporario=erro.codigo in TEMPORARIOS) from erro
        except (OSError, ValueError, KeyError, IndexError, TypeError) as erro:
            raise EnvioFalhouError("Envio incerto: a mensagem pode ter chegado.") from erro
