import datetime as dt
import re
from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.db import Error, transaction
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from auditoria.models import Evento, conferir
from cobranca.servicos import cobrar_agora, gerar_lembretes, montar_cobranca, registrar_promessa
from comprovacao.models import Comprovante, Resposta
from comprovacao.servicos import contestados
from config.base import RegraVioladaError
from contas.models import CodigoEmail
from fiados.models import Fiado
from fiados.servicos import cancelar_fiado, estornar_baixa
from mensageria import EnvioFalhouError, enviar
from mensageria.fila import marcar_interrompidas, processar_uma, reenviar
from mensageria.modelos import Conteudo
from mensageria.models import Mensagem
from mensageria.teste import MensageiroTeste
from testes.apoio import SENHA, nova_empresa, novo_cliente, novo_membro, receber, vender

TESTE = "mensageria.teste.MensageiroTeste"
HORARIO = mock.patch("cobranca.servicos.no_horario", lambda e: True)


@override_settings(MENSAGERIA_BACKEND=TESTE)
class Base(TestCase):
    def setUp(self):
        cache.clear()
        MensageiroTeste.enviadas.clear()
        self.dono = nova_empresa()
        self.empresa = self.dono.empresa
        self.maria = novo_cliente(self.dono)
        self.addCleanup(HORARIO.stop)
        HORARIO.start()

    def recusa(self, trecho, f, *a, **kw):
        with self.assertRaises(RegraVioladaError) as c:
            f(*a, **kw)
        self.assertIn(trecho, str(c.exception))


class Entrada(Base):
    def entrar(self, cliente=None, **kw):
        return (cliente or self.client).post(
            "/entrar/", {"username": "dono@a.test", "password": SENHA, **kw})

    def codigo(self):
        return re.search(r"\b\d{6}\b", mail.outbox[-1].body)[0]

    def test_dono_confirma_por_email(self):
        self.assertRedirects(self.entrar(), "/entrar/codigo/")
        self.assertEqual(self.client.get("/clientes/").status_code, 302)  # ainda não entrou
        codigo = self.codigo()
        errado = "000000" if codigo != "000000" else "111111"
        self.client.post("/entrar/codigo/", {"codigo": errado})
        self.assertEqual(self.client.get("/clientes/").status_code, 302)
        self.assertRedirects(
            self.client.post("/entrar/codigo/", {"codigo": codigo, "lembrar": "on"}), "/painel/")
        self.assertIn("Novo acesso", mail.outbox[-1].subject)
        # O mesmo aparelho não pede de novo; outro pede.
        self.client.post("/sair/")
        self.assertRedirects(self.entrar(), "/painel/")
        self.assertRedirects(self.entrar(Client()), "/entrar/codigo/", fetch_redirect_response=False)
        # Trocar a senha esquece o aparelho.
        self.client.post("/sair/")
        self.dono.usuario.refresh_from_db()
        self.dono.usuario.set_password("outra-senha-88")
        self.dono.usuario.save()
        self.assertRedirects(self.entrar(password="outra-senha-88"), "/entrar/codigo/")

    def test_codigo_esgota(self):
        self.entrar()
        certo = self.codigo()
        errado = "000000" if certo != "000000" else "111111"
        for _ in range(5):
            self.client.post("/entrar/codigo/", {"codigo": errado})
        self.client.post("/entrar/codigo/", {"codigo": certo})
        self.assertEqual(self.client.get("/clientes/").status_code, 302)
        self.assertNotIn(certo, CodigoEmail.objects.get().resumo)

    def test_atendente_entra_direto(self):
        novo_membro(self.empresa, "atendente", "at@a.test")
        self.assertRedirects(self.entrar(username="at@a.test"), "/painel/", target_status_code=302)

    def test_muitas_tentativas(self):
        for _ in range(10):
            self.entrar(password="errada")
        self.assertRedirects(self.entrar(), "/entrar/")

    def test_recuperar_senha(self):
        self.client.post("/senha/esqueci/", {"email": "dono@a.test"})
        link = re.search(r"http://testserver(/senha/nova/\S+)", mail.outbox[-1].body)[1]
        r = self.client.get(link, follow=True)
        nova = {"new_password1": "senha-nova-991", "new_password2": "senha-nova-991"}
        self.assertRedirects(self.client.post(r.request["PATH_INFO"], nova), "/entrar/")
        self.assertRedirects(self.entrar(password="senha-nova-991"), "/entrar/codigo/")
        self.assertEqual(len(mail.outbox), 2)
        self.client.post("/senha/esqueci/", {"email": "ninguem@a.test"})
        self.assertEqual(len(mail.outbox), 2)


class Comprovacao(Base):
    def setUp(self):
        super().setUp()
        self.f = vender(self.dono, self.maria, "50,00")
        self.url = f"/c/{self.f.comprovante.token}/"

    def responder(self, **kw):
        return Client().post(self.url, kw, follow=True)

    def test_mensagem_mostra_o_que_levou(self):
        m = processar_uma()
        self.assertEqual(m.situacao, "enviada")
        fone, texto = MensageiroTeste.enviadas[-1]
        self.assertEqual(fone, "5588988887777")
        for trecho in ["Maria", "Arroz 5kg: R$ 50,00", "Total: R$ 50,00", self.url]:
            self.assertIn(trecho, texto)

    def test_abrir_nao_confirma_e_confirmar_guarda_prova(self):
        r = Client().get(self.url)
        self.assertContains(r, "Arroz 5kg")
        self.assertNotContains(r, "52998224725")
        self.assertIn("no-store", r["Cache-Control"])
        self.assertEqual(Resposta.objects.count(), 0)
        self.assertContains(self.responder(tipo="aceite"), "Você confirmou")
        resposta = Resposta.objects.get()
        self.assertEqual(resposta.selo, Evento.objects.get(acao="FIADO_REGISTRADO").selo)
        self.responder(tipo="contestacao", motivo="mudei de ideia")
        self.assertEqual(Resposta.objects.count(), 1)
        self.assertIsNone(conferir(self.empresa))
        with self.assertRaisesMessage(Error, "só aceita inclusão"), transaction.atomic():
            Resposta.objects.update(tipo="contestacao")

    def test_contestar_para_a_cobranca_ate_a_loja_responder(self):
        self.responder(tipo="contestacao", motivo="levei só um arroz")
        self.assertEqual(list(contestados(Fiado.objects)), [self.f])
        self.assertIsNone(montar_cobranca(self.maria))
        self.client.force_login(self.dono.usuario)
        self.assertContains(self.client.get("/painel/"), "contestou")
        self.client.post(f"/fiados/{self.f.pk}/responder/", {"texto": "João levou o outro"})
        self.assertFalse(contestados(Fiado.objects).exists())
        self.assertIn("João levou", Mensagem.objects.first().texto)
        self.assertContains(Client().get(self.url), "João levou")
        self.assertContains(self.responder(tipo="aceite"), "Você confirmou")

    def test_cancelado_e_link_errado(self):
        cancelar_fiado(membro=self.dono, fiado_id=self.f.pk, motivo="valor errado")
        self.assertContains(self.responder(tipo="aceite"), "cancelou este fiado")
        self.assertFalse(Resposta.objects.exists())
        self.assertEqual(Client().get("/c/nao-existe/").status_code, 404)

    def test_avisos_de_baixa_e_estorno(self):
        b = receber(self.dono, self.maria, "20")
        self.assertIn("recebemos R$ 20,00 (Pix). Você deve agora: R$ 30,00",
                      Mensagem.objects.first().texto)
        estornar_baixa(membro=self.dono, baixa_id=b.pk, motivo="lançado errado")
        self.assertIn("estornado. Você deve agora: R$ 50,00", Mensagem.objects.first().texto)

    def test_sem_whatsapp_confirmado_nao_enfileira(self):
        self.maria.telefone_confirmado_em = None
        self.maria.save()
        antes = Mensagem.objects.count()
        vender(self.dono, self.maria, motivo_liberacao="sem celular hoje")
        self.assertEqual((Mensagem.objects.count(), Comprovante.objects.count()), (antes, 2))


class Fila(Base):
    def test_temporario_repete_e_definitivo_falha(self):
        vender(self.dono, self.maria)
        with mock.patch("mensageria.fila.enviar", side_effect=EnvioFalhouError("x", temporario=True)):
            self.assertEqual(processar_uma().situacao, "pendente")
        self.assertIsNone(processar_uma())  # espera antes de repetir
        Mensagem.objects.update(proxima_em=timezone.now())
        with mock.patch("mensageria.fila.enviar", side_effect=EnvioFalhouError("sem WhatsApp")):
            m = processar_uma()
        self.assertEqual((m.situacao, m.erro), ("falhou", "sem WhatsApp"))
        reenviar(m.pk, self.dono)
        self.assertEqual(processar_uma().situacao, "enviada")

    def test_interrompida_nao_repete(self):
        vender(self.dono, self.maria)
        Mensagem.objects.update(situacao="enviando",
                                proxima_em=timezone.now() - dt.timedelta(minutes=6))
        self.assertEqual(marcar_interrompidas(), 1)
        self.assertIsNone(processar_uma())

    @override_settings(MENSAGERIA_BACKEND="mensageria.baileys.MensageiroBaileys")
    def test_ficticio_nunca_recebe_e_lista_restringe(self):
        c = Conteudo("oi", "x")
        with mock.patch("mensageria.baileys._chamar", return_value={"id": "A1"}) as chamar:
            for demo in ("5588988887777", "5588900000003"):
                with self.assertRaisesMessage(EnvioFalhouError, "fictício"):
                    enviar(self.empresa, demo, c)
            with override_settings(WHATSAPP_SO_PARA=["5588911112222"]):
                with self.assertRaisesMessage(EnvioFalhouError, "WHATSAPP_SO_PARA"):
                    enviar(self.empresa, "5588933334444", c)
            chamar.assert_not_called()
            self.assertEqual(enviar(self.empresa, "5588933334444", c), "A1")
            self.assertEqual(chamar.call_args.args[0], self.empresa)


@override_settings(MENSAGERIA_BACKEND="mensageria.baileys.MensageiroBaileys")
class ConexaoBaileys(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.dono.usuario)

    def ponte(self, *respostas):
        p = mock.patch("mensageria.baileys._chamar", side_effect=respostas)
        self.addCleanup(p.stop)
        return p.start()

    def test_mostra_qr_e_registra(self):
        chamar = self.ponte({"estado": "conectando"}, {"estado": "aguardando_qr", "qr": "abc"},
                            {"estado": "conectado", "numero": "5588911112222"})
        r = self.client.post("/whatsapp/", {"acao": "conectar"}, follow=True)
        self.assertContains(r, "data:image/svg+xml")
        self.assertEqual([c.args[0] for c in chamar.call_args_list], [self.empresa] * 2)
        self.assertEqual(Evento.objects.first().acao, "CONEXAO_WHATSAPP_PEDIDA")
        self.assertEqual(self.client.get("/whatsapp/estado/").json()["rotulo"], "Conectado")

    def test_recusa_aparece_na_tela(self):
        self.ponte({"estado": "conectando", "erro": "405"})
        self.assertContains(self.client.get("/whatsapp/"), "recusou a conexão (código 405)")

    def test_servico_desligado(self):
        self.ponte(*[ConnectionRefusedError()] * 2)
        r = self.client.post("/whatsapp/", {"acao": "conectar"}, follow=True)
        self.assertContains(r, "desligado")
        self.assertFalse(Evento.objects.filter(acao="CONEXAO_WHATSAPP_PEDIDA").exists())

    def test_so_o_dono(self):
        self.client.force_login(novo_membro(self.empresa, "gerente", "g@a.test").usuario)
        for url in ("/whatsapp/", "/whatsapp/estado/"):
            self.assertEqual(self.client.get(url).status_code, 403)


class Cobranca(Base):
    def setUp(self):
        super().setUp()
        self.empresa.config.cobranca_automatica = True
        self.empresa.config.save()
        hoje = self.empresa.hoje()
        self.f = vender(self.dono, self.maria, "50,00", vencimentos=[hoje - dt.timedelta(days=3)],
                        ocorrido_em=timezone.now() - dt.timedelta(days=10))
        Mensagem.objects.all().delete()

    def test_regua_uma_por_dia_com_dados_da_loja(self):
        self.assertEqual((gerar_lembretes(), gerar_lembretes()), (1, 0))
        self.recusa("já foi cobrado hoje", cobrar_agora, self.maria, self.dono)
        self.assertEqual(processar_uma().situacao, "enviada")
        texto = MensageiroTeste.enviadas[-1][1]
        for trecho in ["venceu em", "R$ 50,00", "CNPJ 11222333000181", "Rua das Flores"]:
            self.assertIn(trecho, texto)

    def test_so_nos_dias_da_regua_e_se_ligada(self):
        self.empresa.config.dias_lembretes = "0, 10"
        self.empresa.config.save()
        self.assertEqual(gerar_lembretes(), 0)
        self.empresa.config.dias_lembretes, self.empresa.config.cobranca_automatica = "3", False
        self.empresa.config.save()
        self.assertEqual(gerar_lembretes(), 0)

    def test_pagou_depois_de_entrar_na_fila(self):
        gerar_lembretes()
        receber(self.dono, self.maria, "50")
        situacoes = {m.tipo: m.situacao for m in (processar_uma(), processar_uma())}
        self.assertEqual(situacoes, {"cobranca": "cancelada", "recebimento": "enviada"})

    def test_promessa_segura_a_cobranca(self):
        registrar_promessa(self.maria, self.empresa.hoje() + dt.timedelta(days=2), self.dono)
        self.assertEqual(gerar_lembretes(), 0)
        self.recusa("prometeu pagar", cobrar_agora, self.maria, self.dono)

    def test_fora_do_horario(self):
        HORARIO.stop()
        try:
            for hora, dia, pode in [(7, 11, False), (8, 11, True), (18, 11, False), (10, 13, False)]:
                agora = dt.datetime(2026, 12, dia, hora, 30, tzinfo=self.empresa.fuso)
                with mock.patch("cobranca.servicos.timezone.now", return_value=agora):
                    from cobranca.servicos import no_horario
                    self.assertEqual(no_horario(self.empresa), pode, (hora, dia))
        finally:
            HORARIO.start()
