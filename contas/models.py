import uuid

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models


class UsuarioManager(BaseUserManager):
    def create_user(self, email, password=None, **extra):
        usuario = self.model(email=email.strip().lower(), **extra)
        usuario.set_password(password)
        usuario.save(using=self._db)
        return usuario

    def create_superuser(self, email, password=None, **extra):
        return self.create_user(email, password, is_staff=True, is_superuser=True, **extra)

    def get_by_natural_key(self, email):
        return self.get(email=email.strip().lower())


class Usuario(AbstractUser):
    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    username = first_name = last_name = None
    nome = models.CharField(max_length=120)
    email = models.EmailField("e-mail", unique=True)
    email_confirmado_em = models.DateTimeField(null=True, editable=False)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["nome"]
    objects = UsuarioManager()

    def __str__(self):
        return self.nome


class CodigoEmail(models.Model):
    """Código enviado ao e-mail para confirmar um acesso. Guarda só o resumo."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    usuario = models.ForeignKey(Usuario, models.CASCADE, related_name="codigos")
    resumo = models.CharField(max_length=64)
    criado_em = models.DateTimeField(auto_now_add=True)
    expira_em = models.DateTimeField()
    tentativas = models.PositiveSmallIntegerField(default=0)
    usado_em = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-criado_em"]
