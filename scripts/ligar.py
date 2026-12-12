"""Liga tudo: banco, ponte do WhatsApp, entregador de mensagens e o site.

    python scripts/ligar.py             Ctrl+C desliga tudo, menos o banco
    python scripts/ligar.py --celular   abre também para celulares no mesmo Wi-Fi

Com --celular, os links do WhatsApp abrem no celular. Use só em rede de confiança.
"""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import whatsapp
from dotenv import dotenv_values

RAIZ = Path(__file__).resolve().parent.parent
os.chdir(RAIZ)


def python(*args):
    return [sys.executable, *args]


def desligar(processo):
    if processo.poll() is None:
        if os.name == "nt":  # encerra também o processo filho do runserver
            subprocess.run(["taskkill", "/PID", str(processo.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            processo.terminate()


def ip_na_rede():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 9))  # não envia nada, só descobre a placa de rede usada
        return s.getsockname()[0]


if __name__ == "__main__":
    endereco = "8010"
    if "--celular" in sys.argv:
        ip = ip_na_rede()
        endereco = "0.0.0.0:8010"
        os.environ["SITE_URL"] = f"http://{ip}:8010"
        os.environ["ALLOWED_HOSTS"] = f"localhost,127.0.0.1,{ip}"
        print(f"No celular, no mesmo Wi-Fi: http://{ip}:8010")
    subprocess.run(python("scripts/preparar_banco.py"), check=True)
    whatsapp.preparar_env()  # antes do Django, que lê o .env ao ligar
    subprocess.run(python("manage.py", "migrate", "--verbosity", "0"), check=True)
    processos = []
    try:
        if ".baileys." in dotenv_values(".env").get("MENSAGERIA_BACKEND", ""):
            processos.append(whatsapp.iniciar())
        processos.append(subprocess.Popen(python("manage.py", "mensageiro")))
        site = subprocess.Popen(python("manage.py", "runserver", endereco))
        processos.append(site)
        while site.poll() is None:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for p in processos:
            desligar(p)
