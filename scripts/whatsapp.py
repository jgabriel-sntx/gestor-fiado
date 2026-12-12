"""Liga só a ponte do WhatsApp (Baileys). Normalmente use scripts/ligar.py.

Os pacotes e as sessões ficam em ~/.gestor-fiado/whatsapp, fora do OneDrive.
A pasta `sessoes` dá acesso ao WhatsApp das lojas: nunca copie nem envie a ninguém.
"""
import os
import secrets
import shutil
import subprocess
from pathlib import Path

from dotenv import dotenv_values

RAIZ = Path(__file__).resolve().parent.parent
PASTA = Path.home() / ".gestor-fiado" / "whatsapp"
APP, SESSOES = PASTA / "app", PASTA / "sessoes"


def preparar_env():
    """Cria a senha da ponte no .env, se faltar."""
    env = dotenv_values(RAIZ / ".env")
    if not env.get("WHATSAPP_TOKEN"):
        env["WHATSAPP_TOKEN"] = secrets.token_urlsafe(32)
        with open(RAIZ / ".env", "a", encoding="utf-8") as f:
            f.write(f"\nWHATSAPP_TOKEN={env['WHATSAPP_TOKEN']}\n")
    return env


def instalar():
    APP.mkdir(parents=True, exist_ok=True)
    trava = (RAIZ / "whatsapp" / "package-lock.json").read_bytes()
    marca = APP / "instalado.lock"
    for nome in ("package.json", "package-lock.json", "servidor.mjs"):
        shutil.copy(RAIZ / "whatsapp" / nome, APP / nome)
    if not marca.exists() or marca.read_bytes() != trava:
        subprocess.run([shutil.which("npm"), "ci", "--ignore-scripts", "--no-fund"],
                       cwd=APP, check=True)
        marca.write_bytes(trava)


def iniciar():
    env = preparar_env()
    instalar()
    return subprocess.Popen([shutil.which("node"), "servidor.mjs"], cwd=APP, env={
        **os.environ, "WHATSAPP_TOKEN": env["WHATSAPP_TOKEN"], "WHATSAPP_SESSOES": str(SESSOES),
        "WHATSAPP_PORTA": env.get("WHATSAPP_PORTA") or "3010"})


if __name__ == "__main__":
    try:
        iniciar().wait()
    except KeyboardInterrupt:
        pass
