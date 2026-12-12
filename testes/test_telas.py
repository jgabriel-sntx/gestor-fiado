import datetime as dt
import re
import uuid

from django.core import mail
from django.test import TestCase

from auditoria.models import Evento
from catalogo.models import Produto
from clientes.models import Cliente
from empresas.models import Membro
from fiados.models import Baixa, Fiado
from testes.apoio import (ENDERECO, SENHA, nova_empresa, novo_cliente, novo_membro, receber,
                          vender)


class Base(TestCase):
    def setUp(self):
        self.dono = nova_empresa()
        self.empresa = self.dono.empresa
        self.atendente = novo_membro(self.empresa, "atendente", "at@a.test")
        self.maria = novo_cliente(self.dono)
        self.client.force_login(self.dono.usuario)

    def cadastro(self, **kw):
        return {"nome": "José Lima", "cpf": "111.444.777-35", "nascimento": "1990-05-05",
                "telefone": "(88) 97777-6666", "situacao": "ativo", **ENDERECO, **kw}


class Isolamento(Base):
    def test_outra_loja_recebe_404_em_tudo(self):
        f = vender(self.dono, self.maria)
        b = receber(self.dono, self.maria, "1")
        a = self.maria.autorizados.create(nome="João", parentesco="filho")
        p = Produto.objects.get()
        intruso = nova_empresa("Mercadinho B", "dono@b.test")
        self.client.force_login(intruso.usuario)
        c = self.maria.pk
        for url in [f"/clientes/{c}/", f"/clientes/{c}/editar/", f"/clientes/{c}/confirmar/",
                    f"/clientes/{c}/fiado/", f"/clientes/{c}/receber/",
                    f"/clientes/{c}/saldo-inicial/", f"/fiados/{f.pk}/", f"/produtos/{p.pk}/"]:
            self.assertEqual(self.client.get(url).status_code, 404, url)
        for url in [f"/clientes/{c}/fiado/", f"/clientes/{c}/receber/",
                    f"/fiados/{f.pk}/cancelar/", f"/baixas/{b.pk}/estornar/",
                    f"/autorizados/{a.pk}/alternar/", f"/clientes/{c}/autorizados/",
                    f"/produtos/{p.pk}/juntar/", f"/fiados/{f.pk}/comprovante/",
                    f"/fiados/{f.pk}/responder/", f"/clientes/{c}/cobrar/",
                    f"/clientes/{c}/promessa/", f"/equipe/{self.atendente.pk}/"]:
            self.assertEqual(self.client.post(url, {"motivo": "tentativa"}).status_code, 404, url)
        self.client.post("/loja/trocar/", {"empresa": str(self.empresa.pk)})
        self.assertNotContains(self.client.get("/clientes/"), "Maria")
        self.assertNotContains(self.client.get("/painel/"), "Maria")
        self.assertEqual(self.client.get("/produtos/sugestoes/?q=arroz").json()["produtos"], [])

    def test_papeis(self):
        self.client.force_login(self.atendente.usuario)
        for url in ["/equipe/", "/configuracoes/", "/auditoria/", "/produtos/novo/"]:
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.client.post("/exportar/clientes/").status_code, 403)
        self.assertRedirects(self.client.get("/painel/"), "/clientes/")
        self.client.post(f"/clientes/{self.maria.pk}/editar/",
                         self.cadastro(limite="9999", cpf="529.982.247-25"))
        self.maria.refresh_from_db()
        self.assertEqual((self.maria.nome, self.maria.limite), ("José Lima", 400))
        self.atendente.ativo = False
        self.atendente.save()
        self.assertEqual(self.client.get("/clientes/").status_code, 403)

    def test_sem_login(self):
        self.assertRedirects(self.client.get("/"), "/painel/")
        self.client.logout()
        self.assertContains(self.client.get("/"), "Criar conta")
        self.assertRedirects(self.client.get("/clientes/"), "/entrar/?next=/clientes/")


class Telas(Base):
    def test_todas_abrem(self):
        f = vender(self.dono, self.maria)
        receber(self.dono, self.maria, "1")
        c, p = self.maria.pk, Produto.objects.get().pk
        for url in ["/painel/", "/clientes/", "/clientes/?q=mar", "/clientes/?filtro=devendo",
                    "/clientes/novo/", f"/clientes/{c}/", f"/clientes/{c}/editar/",
                    f"/clientes/{c}/fiado/", f"/clientes/{c}/saldo-inicial/",
                    f"/clientes/{c}/receber/", f"/clientes/{c}/receber/?abatimento",
                    f"/fiados/{f.pk}/", "/produtos/", "/produtos/?novos", "/produtos/novo/",
                    f"/produtos/{p}/", "/equipe/", "/configuracoes/", "/auditoria/?conferir=1",
                    "/senha/", "/mensagens/"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_criar_conta_e_entrar(self):
        self.client.logout()
        r = self.client.post("/criar-conta/", {
            "nome": "Ana", "email": "ANA@loja.test", "senha": SENHA,
            "nome_fantasia": "Loja da Ana", "tipo_documento": "cnpj",
            "documento": "12.ABC.345/01DE-35", "telefone": "88999990000", "segmento": "bar",
            "fuso_horario": "America/Sao_Paulo", **ENDERECO})
        self.assertRedirects(r, "/entrar/codigo/")
        self.assertRedirects(self.client.get("/clientes/"), "/entrar/?next=/clientes/")
        m = Membro.objects.get(usuario__email="ana@loja.test")
        self.assertTrue(m.e_dono and m.empresa.config.consumo_no_local_padrao)
        codigo = re.search(r"\b\d{6}\b", mail.outbox[-1].body)[0]
        self.assertRedirects(self.client.post("/entrar/codigo/", {"codigo": codigo}), "/clientes/")
        m.usuario.refresh_from_db()
        self.assertIsNotNone(m.usuario.email_confirmado_em)

    def test_cadastro_completo_e_obrigatorio(self):
        def erros(**kw):
            return self.client.post("/clientes/novo/", self.cadastro(**kw)).context["form"].errors
        for campo in ["cpf", "nascimento", "telefone", "logradouro", "numero", "bairro",
                      "cidade", "uf"]:
            self.assertIn(campo, erros(**{campo: ""}))
        menor = str(dt.date.today() - dt.timedelta(days=17 * 365))
        self.assertIn("nascimento", erros(nascimento=menor))
        self.assertIn("cpf", erros(cpf="52998224725"))
        r = self.client.post("/clientes/novo/", self.cadastro())
        jose = Cliente.objects.get(cpf="11144477735")
        self.assertRedirects(r, f"/clientes/{jose.pk}/confirmar/")

    def test_trocar_numero_pede_nova_confirmacao(self):
        self.client.post(f"/clientes/{self.maria.pk}/editar/", self.cadastro(cpf="52998224725"))
        self.maria.refresh_from_db()
        self.assertIsNone(self.maria.telefone_confirmado_em)
        self.assertEqual(Evento.objects.first().dados["telefone"],
                         {"antes": "5588988887777", "depois": "5588977776666"})

    def venda(self, **kw):
        return {"chave_envio": str(uuid.uuid4()), "item_descricao": ["Arroz 5kg", ""],
                "item_quantidade": ["2", "1"], "item_unidade": ["un", "un"],
                "item_preco": ["28,90", ""], **kw}

    def test_vender_receber_cancelar(self):
        url = f"/clientes/{self.maria.pk}/fiado/"
        r = self.client.post(url, self.venda(item_preco=["900", ""]))
        self.assertContains(r, "Passa do limite", status_code=422)
        self.assertContains(r, "Liberar mesmo assim", status_code=422)
        self.assertRedirects(self.client.post(url, self.venda()), f"/clientes/{self.maria.pk}/")
        f = Fiado.objects.get()
        self.assertContains(self.client.get(f"/clientes/{self.maria.pk}/"), "57,80")
        self.client.post(f"/clientes/{self.maria.pk}/receber/",
                         {"chave_envio": str(uuid.uuid4()), "valor": "7,80", "forma": "pix"})
        self.client.post(f"/baixas/{Baixa.objects.get().pk}/estornar/", {"motivo": "lancei errado"})
        self.client.post(f"/fiados/{f.pk}/cancelar/", {"motivo": "lancei errado"})
        self.assertContains(self.client.get(f"{url}?corrige={f.pk}"), "28,90")
        self.client.post(f"{url}?corrige={f.pk}", self.venda())
        self.assertEqual(Fiado.objects.get(numero=2).substitui, f)

    def test_entrada_ruim_nao_derruba(self):
        url = f"/clientes/{self.maria.pk}/fiado/"
        for kw in [{"chave_envio": "x"}, {"vencimento": "ontem"}, {"ocorrido_em": "x"},
                   {"retirado_por": "x"}, {"item_quantidade": ["nan", ""]},
                   {"vencimento": "2001-01-01"}]:
            self.assertEqual(self.client.post(url, self.venda(**kw)).status_code, 422, kw)
        self.assertEqual(self.client.get(f"{url}?corrige=x").status_code, 404)

    def test_juntar_e_codigo_de_barras(self):
        vender(self.dono, self.maria)
        p = Produto.objects.get()
        bom = Produto.objects.create(empresa=self.empresa, nome="Arroz Tio João", preco=30,
                                     codigo_barras="7891234567895")
        r = self.client.get("/produtos/sugestoes/?q=7891234567895").json()
        self.assertTrue(r["exato"])
        self.client.post(f"/produtos/{p.pk}/juntar/", {"principal": bom.nome})
        self.assertEqual(vender(self.dono, self.maria).itens.get().produto, bom)

    def test_exportar_neutraliza_formula_e_registra(self):
        novo_cliente(self.dono, cpf="11144477735", nome="=cmd|calc")
        r = self.client.post("/exportar/clientes/")
        self.assertIn("'=cmd", r.content.decode())
        self.client.post("/exportar/lancamentos/")
        self.assertEqual(Evento.objects.first().acao, "DADOS_EXPORTADOS")

    def test_configuracoes_e_equipe(self):
        self.client.post("/configuracoes/", {
            "qual": "config", "c-limite_padrao": "250,00", "c-dia_vencimento": "5",
            "c-dias_minimos_vencimento": "5", "c-dias_atraso_bloqueio": "30",
            "c-dias_retroativos_atendente": "1", "c-minutos_desfazer": "10",
            "c-dias_lembretes": "-3, 0, 5"})
        self.empresa.config.refresh_from_db()
        self.assertEqual(self.empresa.config.limite_padrao, 250)
        self.client.post("/equipe/", {"nome": "Bia", "email": "bia@a.test", "senha": SENHA,
                                      "papel": "atendente"})
        self.assertTrue(Membro.objects.filter(usuario__email="bia@a.test").exists())
        self.client.post(f"/equipe/{self.dono.pk}/", {"papel": "atendente", "ativo": "on"})
        self.dono.refresh_from_db()
        self.assertTrue(self.dono.e_dono)
