"""Baileys: WhatsApp não oficial, uma sessão por loja. Serve para validar o sistema."""
import json
import urllib.error
import urllib.request

import segno
from django.conf import settings

from mensageria import EnvioFalhouError

ROTULOS = {
    "conectado": "Conectado", "conectando": "Conectando",
    "aguardando_qr": "Esperando a leitura do QR code", "desconectado": "Desconectado",
    "bloqueado": "Número bloqueado pelo WhatsApp", "desligado": "Serviço desligado",
}


def _chamar(empresa, acao="", dados=None, metodo="GET", timeout=20):
    pedido = urllib.request.Request(
        f"{settings.WHATSAPP_URL}/lojas/{empresa.pk}" + (f"/{acao}" if acao else ""),
        data=json.dumps(dados).encode() if dados is not None else None, method=metodo,
        headers={"Authorization": f"Bearer {settings.WHATSAPP_TOKEN}",
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(pedido, timeout=timeout) as resposta:
        return json.load(resposta)


def _estado(empresa, *args, **kw):
    """Estado da loja para a tela. O QR code vira desenho aqui, sem passar por terceiros."""
    try:
        e = _chamar(empresa, *args, **kw)
    except (OSError, ValueError):
        e = {"estado": "desligado"}
    qr = e.get("qr")
    rotulo = ROTULOS.get(e["estado"], e["estado"])
    if e["estado"] == "conectando" and e.get("erro"):
        rotulo = f"O WhatsApp recusou a conexão (código {e['erro']}). Tentando de novo"
    return {"estado": e["estado"], "rotulo": rotulo,
            "numero": e.get("numero", ""),
            "qr": segno.make(qr, error="l").svg_data_uri(scale=5, border=4) if qr else ""}


def estado(empresa):
    return _estado(empresa, timeout=3)


def conectar(empresa):
    return _estado(empresa, "conectar", metodo="POST")


def desconectar(empresa):
    return _estado(empresa, metodo="DELETE")


class MensageiroBaileys:
    def enviar(self, empresa, telefone, conteudo):
        try:
            return _chamar(empresa, "enviar", {"telefone": telefone, "texto": conteudo.texto},
                           metodo="POST")["id"]
        except urllib.error.HTTPError as erro:
            if erro.code == 503:
                raise EnvioFalhouError("O WhatsApp da loja está desconectado.",
                                       temporario=True) from erro
            if erro.code == 422:
                raise EnvioFalhouError("Este número não tem WhatsApp.") from erro
            if erro.code == 500:
                raise EnvioFalhouError("Envio incerto: a mensagem pode ter chegado.") from erro
            raise EnvioFalhouError(f"O serviço de WhatsApp recusou ({erro.code}).") from erro
        except urllib.error.URLError as erro:
            if isinstance(erro.reason, ConnectionRefusedError):
                raise EnvioFalhouError("O serviço de WhatsApp está desligado.",
                                       temporario=True) from erro
            raise EnvioFalhouError("Envio incerto: a mensagem pode ter chegado.") from erro
        except (OSError, ValueError, KeyError) as erro:
            # Sem resposta: repetir poderia mandar duas vezes.
            raise EnvioFalhouError("Envio incerto: a mensagem pode ter chegado.") from erro
