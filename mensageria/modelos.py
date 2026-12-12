"""Os modelos de mensagem que cada loja registra na Meta.

Regras da Meta que moldam estes textos: o corpo não começa nem termina com
lacuna, duas lacunas não ficam coladas e o total não passa de 1.024 letras.
Mudar um corpo exige nova aprovação em todas as lojas.
"""
from dataclasses import dataclass, field

from django.conf import settings

IDIOMA = "pt_BR"
MAX_CORPO = 1024

# nome: (corpo, exemplos, texto do botão com link)
MODELOS = {
    "fiado_comprovante": (
        "Olá, {{1}}. Seu fiado na loja {{2}} foi registrado.\n\nItens: {{3}}\nTotal: {{4}}\n"
        "Vencimento: {{5}}\n\nConfira e confirme pelo botão, ou avise se algo estiver errado.",
        ["Maria", "Mercadinho Exemplo", "1 un Arroz 5kg: R$ 28,90; 2 un Feijão 1kg: R$ 17,00",
         "R$ 45,90", "10/01/2027"], "Conferir fiado"),
    "fiado_resposta": (
        "Olá, {{1}}. A loja {{2}} respondeu ao seu aviso sobre o fiado de {{3}}.\n\n"
        "Resposta: {{4}}\n\nConfira e confirme pelo botão, ou avise se ainda estiver errado.",
        ["Maria", "Mercadinho Exemplo", "R$ 45,90", "Seu filho João retirou o outro pacote"],
        "Conferir fiado"),
    "fiado_aviso": (
        "Olá, {{1}}. A loja {{2}} registrou na sua conta: {{3}}, no valor de {{4}}.\n\n"
        "Você deve agora: {{5}}.\n\nSe algo estiver errado, fale com a loja.",
        ["Maria", "Mercadinho Exemplo", "recebimento (Pix)", "R$ 20,00", "R$ 25,90"], ""),
    "fiado_lembrete": (
        "Olá, {{1}}. Este é um lembrete do seu fiado na loja {{2}}.\n\nFiados: {{3}}\n"
        "Total: {{4}}\n\nSe já pagou ou se algo estiver errado, fale com a loja.\n\n"
        "Dados da loja: {{5}}.\nObrigado.",
        ["Maria", "Mercadinho Exemplo", "Fiado 2: R$ 45,90, venceu em 10/01/2027", "R$ 45,90",
         "Mercadinho Exemplo, CNPJ 11222333000181, Rua das Flores, 10, Crato/CE"], ""),
}
CODIGO = "fiado_codigo"


@dataclass(frozen=True)
class Conteudo:
    """O que enviar. A API oficial usa o modelo; o Baileys e o teste usam o texto."""

    texto: str
    modelo: str
    parametros: list = field(default_factory=list)
    botao: str = ""  # final do link


def limpar(valores):
    """Uma linha só, com tamanho razoável."""
    limpos = [" ".join(str(v).split()) or "-" for v in valores]
    return [v if len(v) <= 450 else v[:449].rstrip() + "…" for v in limpos]


def cabe(modelo, valores):
    fixo = len(MODELOS[modelo][0]) - 5 * len(valores)  # cada lacuna {{n}} tem 5 letras
    return fixo + sum(map(len, valores)) <= MAX_CORPO


def definicao(nome):
    """O pedido de criação do modelo, no formato da Meta."""
    if nome == CODIGO:
        return {
            "name": nome, "language": IDIOMA, "category": "authentication",
            "components": [
                {"type": "body", "add_security_recommendation": True},
                {"type": "footer", "code_expiration_minutes": 10},
                {"type": "buttons", "buttons": [
                    {"type": "otp", "otp_type": "copy_code", "text": "Copiar código"}]}]}
    corpo, exemplos, botao = MODELOS[nome]
    componentes = [{"type": "body", "text": corpo, "example": {"body_text": [exemplos]}}]
    if botao:
        componentes.append({"type": "buttons", "buttons": [{
            "type": "url", "text": botao, "url": f"{settings.SITE_URL}/c/{{{{1}}}}",
            "example": [f"{settings.SITE_URL}/c/exemplo"]}]})
    return {"name": nome, "language": IDIOMA, "category": "utility",
            "parameter_format": "positional", "components": componentes}


def envio(conteudo):
    """O bloco `template` do envio."""
    partes = [{"type": "body", "parameters": [
        {"type": "text", "text": p} for p in conteudo.parametros]}]
    if conteudo.botao:
        partes.append({"type": "button", "sub_type": "url", "index": "0",
                       "parameters": [{"type": "text", "text": conteudo.botao}]})
    return {"name": conteudo.modelo, "language": {"code": IDIOMA}, "components": partes}
