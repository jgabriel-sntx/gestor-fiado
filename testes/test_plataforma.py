import re

from django.core import mail
from django.test import TestCase, override_settings

from auditoria.models import Evento
from contas.models import Usuario
from contas.plataforma import garantir_administrador
from empresas.models import Empresa
from testes.apoio import nova_empresa, novo_cliente, vender


@override_settings(ADMIN_EMAIL="Eu@Plataforma.test")
class Plataforma(TestCase):
    def setUp(self):
        self.dono = nova_empresa()
        self.admin = garantir_administrador()

    def entrar(self):
        self.client.force_login(self.admin)

    def test_criado_sem_senha_conhecida_e_recupera_por_email(self):
        self.assertEqual(self.admin.email, "eu@plataforma.test")
        self.assertTrue(self.admin.is_superuser and self.admin.has_usable_password())
        self.assertEqual(garantir_administrador().pk, self.admin.pk)
        self.client.post("/senha/esqueci/", {"email": "eu@plataforma.test"})
        self.assertIn("/senha/nova/", mail.outbox[-1].body)

    def test_login_do_admin_passa_pelo_codigo(self):
        r = self.client.get("/plataforma/")
        self.assertRedirects(r, "/plataforma/login/?next=/plataforma/", target_status_code=302)
        self.assertRedirects(self.client.get("/plataforma/login/?next=/plataforma/"),
                             "/entrar/?next=%2Fplataforma%2F", fetch_redirect_response=False)
        self.admin.set_password("senha-forte-do-admin")
        self.admin.save()
        r = self.client.post("/entrar/?next=/plataforma/",
                             {"username": self.admin.email, "password": "senha-forte-do-admin",
                              "next": "/plataforma/"})
        self.assertRedirects(r, "/entrar/codigo/")
        codigo = re.search(r"\b\d{6}\b", mail.outbox[-1].body)[0]
        self.assertRedirects(self.client.post("/entrar/codigo/", {"codigo": codigo}),
                             "/plataforma/")

    def test_ve_lojas_e_suspende_com_registro(self):
        self.entrar()
        r = self.client.get("/plataforma/empresas/empresa/")
        self.assertContains(r, "Mercadinho A")
        self.client.post("/plataforma/empresas/empresa/", {
            "action": "somente_leitura", "_selected_action": [str(self.dono.empresa.pk)]})
        self.dono.empresa.refresh_from_db()
        self.assertEqual(self.dono.empresa.situacao, Empresa.Situacao.SOMENTE_LEITURA)
        evento = Evento.objects.get(acao="SITUACAO_ALTERADA_PELA_PLATAFORMA")
        self.assertEqual(evento.dados["por"], "eu@plataforma.test")

    def test_nao_ve_dados_da_loja(self):
        maria = novo_cliente(self.dono)
        vender(self.dono, maria)
        self.entrar()
        for url in ["/plataforma/clientes/cliente/", "/plataforma/fiados/fiado/",
                    "/plataforma/auditoria/evento/"]:
            self.assertEqual(self.client.get(url).status_code, 404, url)
        r = self.client.get("/plataforma/mensageria/mensagem/")
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Arroz")
        self.assertNotContains(r, maria.telefone)

    def test_dono_de_loja_nao_entra(self):
        self.client.force_login(self.dono.usuario)
        self.assertEqual(self.client.get("/plataforma/").status_code, 302)

    def test_sem_loja_ve_atalho(self):
        self.entrar()
        self.assertContains(self.client.get("/clientes/"), "painel da plataforma")
