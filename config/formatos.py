"""Leitura e exibição de valores no formato brasileiro."""
import re
from decimal import ROUND_HALF_UP, Decimal

from django import template
from django.templatetags.static import static
from django.utils.html import format_html

from config.base import RegraVioladaError

register = template.Library()


def arredondar(valor):
    return valor.quantize(Decimal("0.01"), ROUND_HALF_UP)


def ler_decimal(texto, campo, *, casas, maximo):
    texto = (texto or "").strip().replace("R$", "").replace(" ", "")
    if "," in texto:
        if not re.fullmatch(r"(\d+|\d{1,3}(\.\d{3})+),\d+", texto):
            raise RegraVioladaError(f"{campo}: número inválido.")
        texto = texto.replace(".", "").replace(",", ".")
    elif casas == 2 and re.fullmatch(r"\d{1,3}(\.\d{3})+", texto):
        texto = texto.replace(".", "")  # 1.500 em dinheiro é mil e quinhentos
    if not re.fullmatch(rf"[0-9]{{1,10}}(\.[0-9]{{1,{casas}}})?", texto):
        raise RegraVioladaError(f"{campo}: número inválido.")
    valor = Decimal(texto)
    if not 0 < valor <= maximo:
        raise RegraVioladaError(f"{campo}: deve ser maior que zero e até {maximo}.")
    return valor


def ler_dinheiro(texto, campo="Valor"):
    return ler_decimal(texto, campo, casas=2, maximo=Decimal("999999.99"))


def ler_quantidade(texto, campo="Quantidade"):
    return ler_decimal(texto, campo, casas=3, maximo=Decimal("99999"))


@register.filter
def decimal_br(valor):
    if valor is None or valor == "":
        return ""
    return f"{Decimal(valor):,.2f}".translate(str.maketrans(",.", ".,"))


def reais(valor):
    return f"R$ {decimal_br(valor or 0)}"


@register.filter("reais")
def reais_na_tela(valor):
    """Com espaço fixo, para o valor não quebrar de linha depois do R$."""
    return reais(valor).replace(" ", "\xa0")


@register.filter
def quantidade(valor):
    return f"{valor:.3f}".rstrip("0").rstrip(".").replace(".", ",")


@register.filter
def telefone(valor):
    d = (valor or "")[2:]
    return f"({d[:2]}) {d[2:-4]}-{d[-4:]}" if len(d) >= 10 else valor


@register.filter
def telefone_ou_nome(valor):
    """Apelido como está; telefone formatado."""
    return telefone(valor).replace("-", "\u2011") if str(valor).isdigit() else valor


@register.filter
def cpf(valor):
    v = valor or ""
    return f"{v[:3]}.{v[3:6]}.{v[6:9]}-{v[9:]}" if len(v) == 11 else v


@register.simple_tag
def icone(nome):
    """Ícone da família Phosphor, do arquivo static/img/icones.svg."""
    return format_html('<svg class="i" aria-hidden="true"><use href="{}#{}"></use></svg>',
                       static("img/icones.svg"), nome)


@register.filter
def iniciais(nome):
    partes = str(nome).split()
    return (partes[0][:1] + (partes[-1][:1] if len(partes) > 1 else "")).upper() if partes else ""
