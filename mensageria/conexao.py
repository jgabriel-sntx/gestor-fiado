"""Liga o número de uma loja à API oficial e registra os modelos."""
from django.conf import settings

from mensageria.modelos import CODIGO, IDIOMA, MODELOS, definicao
from mensageria.models import ContaWhatsApp
from mensageria.oficial import ErroMeta, chamar


def conectar(empresa, telefone_id, conta_id):
    """Confere o número na Meta antes de salvar."""
    numero = chamar(telefone_id, consulta={"fields": "display_phone_number,verified_name"})
    conta, _ = ContaWhatsApp.objects.update_or_create(empresa=empresa, defaults={
        "telefone_id": telefone_id, "conta_id": conta_id,
        "numero": numero.get("display_phone_number", "")[:30],
        "nome": numero.get("verified_name", "")[:120]})
    return conta


def _link(modelo):
    for c in modelo.get("components", []):
        for b in c.get("buttons", []):
            if b.get("type", "").upper() == "URL":
                return b.get("url", "")
    return ""


def sincronizar_modelos(conta):
    """Cria os que faltam e corrige o link se SITE_URL mudou. Devolve {nome: situação}."""
    caminho = f"{conta.conta_id}/message_templates"
    existentes = {m["name"]: m for m in chamar(caminho, consulta={
        "fields": "id,name,language,status,components", "limit": 200}).get("data", [])
        if m.get("language") == IDIOMA}
    situacoes = {}
    for nome in [CODIGO, *MODELOS]:
        novo, atual = definicao(nome), existentes.get(nome)
        try:
            if atual is None:
                situacoes[nome] = chamar(caminho, novo).get("status", "PENDING")
            elif nome != CODIGO and _link(atual) != _link(novo):
                chamar(atual["id"], {"components": novo["components"]})
                situacoes[nome] = "PENDING"
            else:
                situacoes[nome] = atual["status"]
        except ErroMeta as erro:
            situacoes[nome] = f"ERRO: {erro}"[:300]
    conta.modelos = situacoes
    conta.save()
    return situacoes


def link_publico():
    """A Meta precisa alcançar o endereço do botão e dos avisos."""
    return settings.SITE_URL.startswith("https://")
