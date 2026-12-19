"""Produção em um processo só: site, entregador de mensagens e ponte do WhatsApp.

Feito para o Render grátis, que oferece um serviço, 512 MB e nenhum disco.
"""
import os
import signal
import subprocess
import threading
import time
import urllib.request

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from django.core.management import call_command  # noqa: E402
from waitress.server import create_server  # noqa: E402

from config.wsgi import application  # noqa: E402
from mensageria import entrega, fila, usa_baileys  # noqa: E402

PORTA = os.environ.get("PORT", "8010")
parar = threading.Event()


def cuidar_da_ponte():
    """Liga a ponte e religa se ela cair."""
    pasta = os.environ.get("PONTE_PASTA", "/ponte")
    while not parar.is_set():
        processo = subprocess.Popen(
            ["node", "--max-old-space-size=180", "servidor.mjs"], cwd=pasta,
            env={**os.environ, "DJANGO_URL": f"http://127.0.0.1:{PORTA}"})
        processo.wait()
        if not parar.wait(5):
            print("A ponte do WhatsApp caiu. Religando.", flush=True)


def desligar(servidor, trabalhos):
    """O site continua no ar enquanto a ponte salva as sessões, porque é ele quem as guarda."""
    parar.set()
    fila.novidade.set()
    if usa_baileys():
        try:
            urllib.request.urlopen(urllib.request.Request(
                f"{settings.WHATSAPP_URL}/encerrar", data=b"", method="POST",
                headers={"Authorization": f"Bearer {settings.WHATSAPP_TOKEN}"}), timeout=15)
        except OSError as erro:
            print(f"A ponte não respondeu ao desligar: {erro}", flush=True)
    for t in trabalhos:
        t.join(timeout=10)
    servidor.close()
    time.sleep(0.2)
    os._exit(0)


def main():
    call_command("migrate", verbosity=0)
    from contas.plataforma import garantir_administrador
    if garantir_administrador():
        print("Administrador da plataforma pronto.", flush=True)
    servidor = create_server(
        application, host="0.0.0.0", port=PORTA, threads=8, ident=None,
        # O proxy do Render é a única entrada, e o Django precisa do X-Forwarded-Proto.
        clear_untrusted_proxy_headers=False, max_request_body_size=8 * 1024 * 1024)
    trabalhos = [threading.Thread(target=entrega.rodar, args=[parar], daemon=True)]
    if usa_baileys():
        trabalhos.append(threading.Thread(target=cuidar_da_ponte, daemon=True))
    for t in trabalhos:
        t.start()

    def ao_receber_sinal(*_):
        if not parar.is_set():
            threading.Thread(target=desligar, args=[servidor, trabalhos]).start()
    for sinal in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sinal, ao_receber_sinal)
    print(f"No ar na porta {PORTA}.", flush=True)
    servidor.run()


if __name__ == "__main__":
    main()
