"""API oficial com respostas simuladas. Nada sai do computador."""
import hashlib
import hmac
import io
import json
import re
import urllib.error
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import Client, override_settings

from clientes.servicos import enviar_codigo
from mensageria.fila import processar_uma
from mensageria.modelos import CODIGO, MAX_CORPO, MODELOS, cabe, definicao
from mensageria.models import ContaWhatsApp, Mensagem
from testes.apoio import item, nova_empresa, novo_cliente, receber, vender
from testes.test_etapa2 import Base

OFICIAL = override_settings(
    MENSAGERIA_BACKEND="mensageria.oficial.MensageiroOficial", META_TOKEN="chave-falsa",
    META_SEGREDO_APP="segredo", META_SENHA_WEBHOOK="senha", SITE_URL="https://loja.test")


class Meta:
    """Finge ser a Graph API e guarda os pedidos."""

    def __init__(self, *respostas):
        self.respostas, self.pedidos = list(respostas), []

    def __call__(self, pedido, timeout):
        self.pedidos.append((pedido.get_method(), pedido.full_url,
                             json.loads(pedido.data) if pedido.data else None,
                             pedido.get_header("Authorization")))
        r = self.respostas.pop(0) if self.respostas else {"messages": [{"id": "wamid.1"}]}
        if isinstance(r, Exception):
            raise r
        return io.BytesIO(json.dumps(r).encode())


def erro(codigo, http=400):
    corpo = json.dumps({"error": {"code": codigo, "message": "x"}}).encode()
    return urllib.error.HTTPError("u", http, "x", {}, io.BytesIO(corpo))


class Oficial(Base):
    def setUp(self):
        super().setUp()
        OFICIAL.enable()
        self.addCleanup(OFICIAL.disable)
        self.conta = ContaWhatsApp.objects.create(
            empresa=self.empresa, telefone_id="111", conta_id="999", numero="+55 88 9999")
        self.maria.telefone = "5588933334444"  # o número padrão dos testes é o da demonstração
        self.maria.save()

    def meta(self, *respostas):
        m = Meta(*respostas)
        p = mock.patch("urllib.request.urlopen", m)
        p.start()
        self.addCleanup(p.stop)
        return m

    def enviar_um(self, *respostas):
        meta = self.meta(*respostas)
        vender(self.dono, self.maria)
        return processar_uma(), meta


class Envio(Oficial):
    def test_comprovante_usa_numero_da_loja_e_modelo(self):
        m, meta = self.enviar_um()
        self.assertEqual((m.situacao, m.provedor_id), ("enviada", "wamid.1"))
        metodo, url, dados, chave = meta.pedidos[0]
        self.assertTrue(url.endswith("/111/messages"))
        self.assertEqual((metodo, dados["to"], chave),
                         ("POST", "+5588933334444", "Bearer chave-falsa"))
        modelo = dados["template"]
        self.assertEqual((modelo["name"], modelo["language"]["code"]),
                         ("fiado_comprovante", "pt_BR"))
        corpo, botao = modelo["components"]
        self.assertEqual([p["text"] for p in corpo["parameters"]][:4],
                         ["Maria", "Mercadinho A", "1 un Arroz 5kg: R$ 10,00", "R$ 10,00"])
        token = m.cliente.fiados.get().comprovante.token
        self.assertEqual(botao["parameters"][0]["text"], token)
        self.assertEqual(Client().get(f"/c/{token}", follow=True).status_code, 200)

    def test_cada_loja_usa_o_seu(self):
        outra = nova_empresa("Mercadinho B", "dono@b.test")
        ze = novo_cliente(outra, telefone="5588933335555")
        ContaWhatsApp.objects.create(empresa=outra.empresa, telefone_id="222", conta_id="888")
        meta = self.meta()
        vender(self.dono, self.maria)
        vender(outra, ze)
        processar_uma(), processar_uma()
        self.assertEqual([p[1].split("/")[-2] for p in meta.pedidos], ["111", "222"])

    def test_loja_sem_numero_espera(self):
        self.conta.delete()
        m, meta = self.enviar_um()
        self.assertEqual((m.situacao, meta.pedidos), ("pendente", []))

    def test_codigo_vai_no_corpo_e_no_botao(self):
        self.maria.telefone_confirmado_em = None
        self.maria.save()
        meta = self.meta()
        enviar_codigo(self.maria, self.dono)
        modelo = meta.pedidos[0][2]["template"]
        corpo, botao = (c["parameters"][0]["text"] for c in modelo["components"])
        self.assertEqual((modelo["name"], corpo), (CODIGO, botao))
        self.assertRegex(corpo, r"^\d{6}$")

    def test_erros(self):
        for resposta, situacao, trecho in [
                (erro(132001), "pendente", "aprovado"), (erro(130429, 429), "pendente", "Limite"),
                (erro(190, 401), "pendente", "expirou"), (erro(131030), "falhou", "lista de teste"),
                (erro(999), "falhou", "999"), (TimeoutError(), "falhou", "incerto"),
                (urllib.error.HTTPError("u", 502, "x", {}, io.BytesIO(b"<html>")), "falhou",
                 "incerto"), ({}, "falhou", "incerto")]:
            with self.subTest(trecho=trecho):
                Mensagem.objects.all().delete()
                m, _ = self.enviar_um(resposta)
                self.assertEqual(m.situacao, situacao)
                self.assertIn(trecho, m.erro)

    def test_valores_em_uma_linha_e_dentro_do_limite(self):
        self.meta()
        vender(self.dono, self.maria, itens=[
            item("1,00", descricao=f"Produto de nome bem comprido {n} " + "x" * 70)
            for n in range(20)])
        receber(self.dono, self.maria, "1")
        for m in Mensagem.objects.all():
            self.assertTrue(cabe(m.modelo, m.parametros))
            self.assertFalse(any("\n" in p for p in m.parametros))

    def test_modelos_seguem_as_regras_da_meta(self):
        for nome, (corpo, exemplos, _) in MODELOS.items():
            self.assertFalse(corpo.startswith("{{") or corpo.endswith("}}"), nome)
            self.assertEqual(re.findall(r"\{\{(\d)\}\}", corpo),
                             [str(n + 1) for n in range(len(exemplos))])
            self.assertTrue(cabe(nome, exemplos) and len(corpo) < MAX_CORPO)
        botao = definicao("fiado_comprovante")["components"][1]["buttons"][0]
        self.assertEqual(botao["url"], "https://loja.test/c/{{1}}")


class Avisos(Oficial):
    def avisar(self, corpo, segredo="segredo"):
        bruto = json.dumps(corpo).encode()
        marca = hmac.new(segredo.encode(), bruto, hashlib.sha256).hexdigest()
        return Client(enforce_csrf_checks=True).post(
            "/whatsapp/webhook/", bruto, content_type="application/json",
            headers={"X-Hub-Signature-256": f"sha256={marca}"})

    def estado(self, situacao, numero="111", **kw):
        return {"entry": [{"id": "999", "changes": [{"field": "messages", "value": {
            "metadata": {"phone_number_id": numero},
            "statuses": [{"id": "wamid.1", "status": situacao, "timestamp": "1797000000", **kw}]}}]}]}

    def test_confere_endereco(self):
        def get(senha):
            return Client().get("/whatsapp/webhook/", {
                "hub.mode": "subscribe", "hub.verify_token": senha, "hub.challenge": "123"})
        self.assertEqual(get("senha").content, b"123")
        self.assertEqual(get("errada").status_code, 403)
        with override_settings(META_SENHA_WEBHOOK=""):
            self.assertEqual(get("").status_code, 403)

    def test_assinatura(self):
        self.assertEqual(self.avisar({}, "errado").status_code, 403)
        with override_settings(META_SEGREDO_APP=""):
            self.assertEqual(self.avisar({}, "").status_code, 403)
        self.assertEqual(self.avisar({}).status_code, 200)

    def test_entregue_lida_e_fora_de_ordem(self):
        m, _ = self.enviar_um()
        self.avisar(self.estado("read", numero="222"))  # número de outra loja
        m.refresh_from_db()
        self.assertIsNone(m.lida_em)
        for s in ("read", "delivered", "sent", "failed"):
            self.avisar(self.estado(s))
        m.refresh_from_db()
        self.assertEqual((m.situacao, m.situacao_visivel), ("enviada", "Lida"))

    def test_falha_avisada_depois(self):
        m, _ = self.enviar_um()
        self.avisar(self.estado("failed", errors=[{"code": 131042, "title": "x"}]))
        m.refresh_from_db()
        self.assertEqual(m.situacao, "falhou")
        self.assertIn("pagamento", m.erro)

    def test_modelo_aprovado(self):
        self.avisar({"entry": [{"id": "999", "changes": [{
            "field": "message_template_status_update",
            "value": {"event": "APPROVED", "message_template_name": "fiado_aviso"}}]}]})
        self.conta.refresh_from_db()
        self.assertEqual(self.conta.modelos_aprovados, 1)


class Conexao(Oficial):
    NUMERO = {"display_phone_number": "+1 555 0100", "verified_name": "Test"}

    def rodar(self, *args):
        saida = io.StringIO()
        call_command("conectar_whatsapp", "dono@a.test", *args, stdout=saida)
        return saida.getvalue()

    def test_conecta_e_cria_so_o_que_falta(self):
        antigo = {**definicao("fiado_comprovante"), "id": "77", "status": "APPROVED"}
        antigo["components"] = [{"type": "BUTTONS", "buttons": [
            {"type": "URL", "url": "https://antigo.test/c/{{1}}"}]}]
        pronto = {"name": "fiado_aviso", "language": "pt_BR", "status": "APPROVED", "id": "78"}
        meta = self.meta(self.NUMERO, {"success": True}, {"data": [antigo, pronto]},
                         erro(100), {"success": True}, {"status": "PENDING"}, {"status": "PENDING"})
        saida = self.rodar("--telefone-id", "333", "--conta-id", "999")
        self.assertIn("+1 555 0100", saida)
        self.assertIn("fiado_codigo: ERRO", saida)
        self.assertIn("fiado_aviso: APPROVED", saida)
        self.assertTrue(meta.pedidos[4][1].endswith("/77"))  # corrigiu o link do antigo
        self.conta.refresh_from_db()
        self.assertEqual((self.conta.telefone_id, len(self.conta.modelos)), ("333", 5))

    def test_numero_de_outra_loja_e_chave_errada(self):
        outra = nova_empresa("Mercadinho B", "dono@b.test")
        ContaWhatsApp.objects.create(empresa=outra.empresa, telefone_id="222", conta_id="888")
        with self.assertRaisesMessage(CommandError, "outra loja"):
            self.rodar("--telefone-id", "222", "--conta-id", "888")
        self.meta(erro(190, 401))
        with self.assertRaisesMessage(CommandError, "erro 190"):
            self.rodar("--telefone-id", "333", "--conta-id", "999")

    def test_sem_https_conecta_mas_nao_cria_modelos(self):
        meta = self.meta(self.NUMERO)
        with override_settings(SITE_URL="http://localhost:8010"):
            self.assertIn("https público", self.rodar("--telefone-id", "333", "--conta-id", "999"))
        self.assertEqual(len(meta.pedidos), 1)

    def test_mensagem_padrao(self):
        meta = self.meta()
        self.rodar("--testar", "5588911112222")
        self.assertEqual(meta.pedidos[0][2]["template"]["name"], "hello_world")
