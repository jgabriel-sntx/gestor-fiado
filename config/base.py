"""Peças comuns aos models de todos os apps."""
import uuid

from django.core.exceptions import ValidationError
from django.db import models


class RegraVioladaError(Exception):
    """Uma regra do negócio impediu a operação. A mensagem vai para a tela.

    `liberavel` indica que um Gerente pode autorizar informando o motivo.
    """

    def __init__(self, mensagem, *, liberavel=False):
        super().__init__(mensagem)
        self.liberavel = liberavel


class Modelo(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)

    class Meta:
        abstract = True


class SoInclusao(Modelo):
    """Linha que nunca é alterada nem apagada. O banco também recusa (gatilho)."""

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise TypeError(f"{type(self).__name__} só aceita inclusão.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise TypeError(f"{type(self).__name__} não pode ser apagado.")


UFS = [(u, u) for u in (
    "AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO"
).split()]


class Endereco(models.Model):
    cep = models.CharField("CEP", max_length=9, blank=True)
    logradouro = models.CharField("rua", max_length=150)
    numero = models.CharField("número", max_length=10, help_text="Sem número? Escreva S/N.")
    complemento = models.CharField(max_length=80, blank=True)
    bairro = models.CharField(max_length=80)
    cidade = models.CharField(max_length=80)
    uf = models.CharField("estado", max_length=2, choices=UFS)

    class Meta:
        abstract = True

    @property
    def endereco(self):
        partes = [f"{self.logradouro}, {self.numero}", self.complemento, self.bairro,
                  f"{self.cidade}/{self.uf}"]
        return ", ".join(p for p in partes if p)


def so_digitos(valor):
    return "".join(c for c in valor or "" if c in "0123456789")


def limpar_cpf(valor):
    cpf = so_digitos(valor)
    if len(cpf) == 11 and len(set(cpf)) > 1:
        for n in (9, 10):
            soma = sum(int(cpf[i]) * (n + 1 - i) for i in range(n))
            if int(cpf[n]) != soma * 10 % 11 % 10:
                break
        else:
            return cpf
    raise ValidationError("CPF inválido.")


def limpar_cnpj(valor):
    """Aceita também o CNPJ com letras, emitido desde julho de 2026."""
    cnpj = "".join(c for c in (valor or "").upper() if c.isascii() and c.isalnum())
    if len(cnpj) == 14 and cnpj[12:].isdigit() and len(set(cnpj)) > 1:
        pesos = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
        for n in (12, 13):
            resto = sum((ord(c) - 48) * p for c, p in zip(cnpj[:n], pesos[-n:])) % 11
            if int(cnpj[n]) != (0 if resto < 2 else 11 - resto):
                break
        else:
            return cnpj
    raise ValidationError("CNPJ inválido.")


def limpar_telefone(valor):
    """Devolve no formato do WhatsApp: 55 + DDD + número."""
    fone = so_digitos(valor)
    if len(fone) in (12, 13) and fone.startswith("55"):
        fone = fone[2:]
    if len(fone) not in (10, 11) or "0" in fone[:2]:
        raise ValidationError("Telefone inválido. Informe DDD e número.")
    return "55" + fone


def limpar_cep(valor):
    cep = so_digitos(valor)
    if cep and len(cep) != 8:
        raise ValidationError("CEP deve ter 8 números.")
    return cep
