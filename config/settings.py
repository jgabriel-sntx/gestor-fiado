import os
import re
import sys
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.environ["SECRET_KEY"]
DEBUG = os.environ.get("DEBUG") == "1"
ALLOWED_HOSTS = [h for h in os.environ.get("ALLOWED_HOSTS", "").split(",") if h]
if os.environ.get("RENDER_EXTERNAL_HOSTNAME"):  # preenchido pelo Render
    ALLOWED_HOSTS.append(os.environ["RENDER_EXTERNAL_HOSTNAME"])
if not DEBUG:
    ALLOWED_HOSTS.append("127.0.0.1")  # a ponte do WhatsApp, no mesmo servidor

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "contas",
    "empresas",
    "clientes",
    "catalogo",
    "fiados",
    "auditoria",
    "mensageria",
    "comprovacao",
    "cobranca",
]

MIDDLEWARE = [
    "config.saude.SaudeMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "empresas.acesso.MembroMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "empresas.acesso.contexto",
            ],
            "builtins": ["config.formatos"],
        },
    }
]

# As travas do sistema dependem do PostgreSQL (bloqueio de linha e gatilhos).
DATABASES = {"default": dj_database_url.config(conn_max_age=60, conn_health_checks=True)}

AUTH_USER_MODEL = "contas.Usuario"
_V = "django.contrib.auth.password_validation."
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": _V + "UserAttributeSimilarityValidator",
     "OPTIONS": {"user_attributes": ("nome", "email")}},
    {"NAME": _V + "MinimumLengthValidator"},
    {"NAME": _V + "CommonPasswordValidator"},
    {"NAME": _V + "NumericPasswordValidator"},
]
LOGIN_URL = "entrar"
LOGIN_REDIRECT_URL = "painel"
LOGOUT_REDIRECT_URL = "entrar"

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

# Quem entrega as mensagens de WhatsApp. Ver mensageria/__init__.py.
MENSAGERIA_BACKEND = os.environ.get("MENSAGERIA_BACKEND", "")
WHATSAPP_URL = f"http://127.0.0.1:{os.environ.get('WHATSAPP_PORTA', '3010')}"
WHATSAPP_TOKEN = os.environ.get("WHATSAPP_TOKEN", "")
# API oficial. A chave dá acesso aos números de todas as lojas: nunca vai para o banco nem o git.
META_TOKEN = os.environ.get("META_TOKEN", "")
META_SEGREDO_APP = os.environ.get("META_SEGREDO_APP", "")
META_SENHA_WEBHOOK = os.environ.get("META_SENHA_WEBHOOK", "")
META_VERSAO = os.environ.get("META_VERSAO", "v27.0")
DATA_UPLOAD_MAX_MEMORY_SIZE = 4 * 1024 * 1024  # a Meta manda avisos de até 3 MB
# Se preenchido, só estes números recebem mensagem. Útil para testar com segurança.
WHATSAPP_SO_PARA = [n.strip() for n in os.environ.get("WHATSAPP_SO_PARA", "").split(",") if n]

# Endereço usado nos links enviados por WhatsApp e e-mail.
SITE_URL = (os.environ.get("SITE_URL") or os.environ.get("RENDER_EXTERNAL_URL")
            or "http://localhost:8010").rstrip("/")
CSRF_TRUSTED_ORIGINS = [SITE_URL]

# Cabeçalho em que o proxy informa o IP real do visitante. Vazio: conexão direta.
# Só use um que o proxy sempre reescreva, porque este IP vai para a auditoria.
IP_HEADER = os.environ.get("IP_HEADER", "")
# Administrador da plataforma. O painel só existe se ADMIN_CAMINHO estiver preenchido.
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "")
ADMIN_CAMINHO = re.sub(r"[^A-Za-z0-9]", "", os.environ.get("ADMIN_CAMINHO", "")) or (
    "plataforma" if DEBUG else "")
# Se preenchido, só cria conta quem tem o código.
CODIGO_CONVITE = os.environ.get("CODIGO_CONVITE", "")

# Brevo envia por HTTPS (o Render grátis bloqueia SMTP). Sem nada, o e-mail só vai ao terminal.
BREVO_API_KEY = os.environ.get("BREVO_API_KEY", "")
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
EMAIL_BACKEND = f"django.core.mail.backends.{'smtp' if EMAIL_HOST else 'console'}.EmailBackend"
if BREVO_API_KEY:
    EMAIL_BACKEND = "contas.brevo.EmailBackend"
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_USE_TLS = EMAIL_PORT == 587
EMAIL_USE_SSL = EMAIL_PORT == 465
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_TIMEOUT = 15
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "Gestor de Fiado <nao-responda@localhost>")
PASSWORD_RESET_TIMEOUT = 3600

if not DEBUG:
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
    }
    LOGGING = {
        "version": 1, "disable_existing_loggers": False,
        "handlers": {"console": {"class": "logging.StreamHandler"}},
        "root": {"handlers": ["console"], "level": "WARNING"},
    }
    SECURE_SSL_REDIRECT = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 3600

if "test" in sys.argv:
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # só acelera os testes
