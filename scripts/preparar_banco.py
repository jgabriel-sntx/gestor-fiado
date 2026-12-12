"""Cria (uma vez) e liga o PostgreSQL de desenvolvimento deste projeto.

Usa os executáveis do PostgreSQL instalado, mas com dados próprios, na porta
5433 e fora do OneDrive. O servidor da porta 5432 não é tocado.

    python scripts/preparar_banco.py          cria se faltar e liga
    python scripts/preparar_banco.py parar    desliga
"""
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
BIN = Path(os.environ.get("PG_BIN", r"C:\Program Files\PostgreSQL\18\bin"))
DADOS = Path.home() / ".gestor-fiado" / "pgdata"
PORTA = "5433"


def rodar(nome, *args, **kw):
    return subprocess.run([str(BIN / f"{nome}.exe"), *args], **kw)


def criar():
    if (RAIZ / ".env").exists():
        sys.exit("Já existe um .env, mas não o banco. Confira antes de recriar.")
    senha = secrets.token_urlsafe(24)
    DADOS.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        arquivo = Path(tmp) / "senha"
        arquivo.write_text(senha)
        rodar("initdb", "-D", str(DADOS), "-U", "fiado", "-E", "UTF8", "--locale=C",
              "-A", "scram-sha-256", f"--pwfile={arquivo}",
              check=True, stdout=subprocess.DEVNULL)
    (RAIZ / ".env").write_text(
        f"SECRET_KEY={secrets.token_urlsafe(50)}\n"
        "DEBUG=1\n"
        "ALLOWED_HOSTS=localhost,127.0.0.1\n"
        f"DATABASE_URL=postgres://fiado:{senha}@127.0.0.1:{PORTA}/gestor_fiado\n"
        "MENSAGERIA_BACKEND=mensageria.teste.MensageiroTeste\n",
        encoding="utf-8",
    )


def ligar():
    if rodar("pg_ctl", "-D", str(DADOS), "status", stdout=subprocess.DEVNULL).returncode:
        rodar("pg_ctl", "-D", str(DADOS), "-w", "-l", str(DADOS.parent / "pg.log"),
              "-o", f"-p {PORTA} -h 127.0.0.1", "start",
              check=True, stdin=subprocess.DEVNULL,
              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def criar_base():
    import psycopg
    from dotenv import dotenv_values

    url = dotenv_values(RAIZ / ".env")["DATABASE_URL"]
    servidor, nome = url.rsplit("/", 1)
    with psycopg.connect(f"{servidor}/postgres", autocommit=True) as con:
        if not con.execute("select 1 from pg_database where datname=%s", [nome]).fetchone():
            con.execute(f'create database "{nome}"')


if __name__ == "__main__":
    if sys.argv[1:] == ["parar"]:
        rodar("pg_ctl", "-D", str(DADOS), "-m", "fast", "stop")
    else:
        if not DADOS.exists():
            criar()
        ligar()
        criar_base()
        print(f"Banco pronto na porta {PORTA}.")
