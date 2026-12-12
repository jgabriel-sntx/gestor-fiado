import io
import json
import threading
from unittest import mock

from django.core import mail
from django.test import Client, TestCase, override_settings

from mensageria import entrega, fila
from mensageria.models import SessaoWhatsApp
from testes.apoio import ENDERECO, SENHA, nova_empresa, novo_cliente, vender

SENHA_PONTE = {"Authorization": "Bearer ponte"}


@override_settings(WHATSAPP_TOKEN="ponte", IP_HEADER="HTTP_CF_CONNECTING_IP",
                   MENSAGERIA_BACKEND="mensageria.teste.MensageiroTeste")
class Sessoes(TestCase):
    def setUp(self):
        self.dono = nova_empresa()
        self.url = f"/interno/whatsapp/{self.dono.empresa.pk}/"
        self.c = Client(headers=SENHA_PONTE, enforce_csrf_checks=True)

    def test_guarda_criptografado_e_devolve_igual(self):
        self.assertEqual(self.c.get(self.url).status_code, 404)
        corpo = json.dumps({"creds": {"me": "segredo-da-loja"}}).encode()
        self.assertEqual(self.c.put(self.url, corpo).status_code, 204)
        self.assertNotIn(b"segredo", bytes(SessaoWhatsApp.objects.get().dados))
        self.assertEqual(self.c.get(self.url).content, corpo)
        self.assertEqual(self.c.get("/interno/whatsapp/").json(),
                         {"lojas": [str(self.dono.empresa.pk)]})
        with override_settings(SECRET_KEY="outra"):
            self.assertEqual(self.c.get(self.url).status_code, 404)
        self.c.delete(self.url)
        self.assertFalse(SessaoWhatsApp.objects.exists())

    def test_de_fora_nao_existe(self):
        for cliente in [Client(), Client(headers={"Authorization": "Bearer errada"}),
                        Client(headers=SENHA_PONTE, HTTP_CF_CONNECTING_IP="1.2.3.4")]:
            for url in (self.url, "/interno/whatsapp/"):
                self.assertEqual(cliente.get(url).status_code, 404)
            self.assertEqual(cliente.put(self.url, b"{}").status_code, 404)
        with override_settings(WHATSAPP_TOKEN=""):
            self.assertEqual(Client(headers={"Authorization": "Bearer "}).get(self.url).status_code,
                             404)

    def test_ao_reconectar_solta_as_mensagens(self):
        vender(self.dono, novo_cliente(self.dono))
        with mock.patch("mensageria.fila.enviar", side_effect=fila.EnvioFalhouError(
                "x", temporario=True)):
            fila.processar_uma()
        self.assertIsNone(fila.processar_uma())
        self.c.put(self.url + "?abriu=1", b"{}")
        self.assertEqual(fila.processar_uma().situacao, "enviada")


class Entregador(TestCase):
    def test_acorda_com_a_venda(self):
        dono = nova_empresa()
        fila.novidade.clear()
        with self.captureOnCommitCallbacks(execute=True):
            vender(dono, novo_cliente(dono))
        self.assertTrue(fila.novidade.is_set())

    def test_sem_nada_na_fila_descansa(self):
        self.assertEqual(entrega._espera(), entrega.REGUA)

    def test_erro_nao_desliga(self):
        parar, chamadas = threading.Event(), []

        def falha(**kw):
            chamadas.append(1)
            parar.set()
            fila.novidade.set()
            raise RuntimeError
        fila.novidade.set()
        with mock.patch("mensageria.entrega.esvaziar", falha), \
                mock.patch("mensageria.entrega.connection"), \
                mock.patch("mensageria.entrega.close_old_connections"), \
                self.assertLogs("mensageria.entrega", "ERROR"):
            entrega.rodar(parar)
        self.assertEqual(len(chamadas), 1)


class Publico(TestCase):
    def test_saude_sem_banco_e_com_qualquer_host(self):
        with self.assertNumQueries(0):
            r = Client().get("/saude/", headers={"Host": "qualquer.test"})
        self.assertEqual(r.status_code, 200)

    @override_settings(CODIGO_CONVITE="abre-te")
    def test_convite(self):
        dados = {"nome": "Ana", "email": "ana@loja.test", "senha": SENHA,
                 "nome_fantasia": "Loja", "tipo_documento": "cnpj",
                 "documento": "11222333000181", "telefone": "88999990000",
                 "segmento": "bar", "fuso_horario": "America/Sao_Paulo", **ENDERECO}
        for convite in ("", "errado"):
            r = self.client.post("/criar-conta/", {**dados, "convite": convite})
            self.assertIn("convite", r.context["form"].errors)
        self.assertRedirects(self.client.post("/criar-conta/", {**dados, "convite": "abre-te"}),
                             "/entrar/codigo/")

    @override_settings(IP_HEADER="HTTP_CF_CONNECTING_IP")
    def test_ip_vem_do_proxy_e_lixo_vira_vazio(self):
        from django.test import RequestFactory

        from empresas.acesso import ip_do_visitante
        rf = RequestFactory()
        self.assertEqual(ip_do_visitante(rf.get("/", HTTP_CF_CONNECTING_IP="2.2.2.2")), "2.2.2.2")
        self.assertIsNone(ip_do_visitante(rf.get("/", HTTP_CF_CONNECTING_IP="<script>")))

    @override_settings(EMAIL_BACKEND="contas.brevo.EmailBackend", BREVO_API_KEY="chave")
    def test_brevo(self):
        with mock.patch("urllib.request.urlopen") as abrir:
            abrir.return_value.__enter__.return_value = io.BytesIO(b"{}")
            mail.send_mail("Oi", "Texto", "Gestor <eu@x.test>", ["ana@x.test"])
        pedido = abrir.call_args.args[0]
        corpo = json.loads(pedido.data)
        self.assertEqual(corpo["sender"], {"name": "Gestor", "email": "eu@x.test"})
        self.assertEqual((corpo["to"], corpo["textContent"]), ([{"email": "ana@x.test"}], "Texto"))
        with mock.patch("urllib.request.urlopen", side_effect=OSError), \
                self.assertRaises(OSError):
            mail.send_mail("Oi", "Texto", None, ["ana@x.test"])
