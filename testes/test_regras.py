import datetime as dt
import threading
import uuid
from decimal import Decimal as D

from django.core.exceptions import ValidationError
from django.db import Error, connection, transaction
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from auditoria.models import Evento, conferir
from catalogo.models import Produto
from clientes.models import CodigoConfirmacao
from clientes.servicos import confirmar_codigo, enviar_codigo
from config.base import RegraVioladaError, limpar_cnpj, limpar_cpf, limpar_telefone
from config.formatos import ler_dinheiro, ler_quantidade
from empresas.models import Configuracao, Empresa
from empresas.servicos import alterar_membro
from fiados.models import Alocacao, Baixa, Fiado, Item, Parcela
from fiados.servicos import (cancelar_fiado, estornar_baixa, saldo_devedor, saldo_vencido,
                             situacao)
from mensageria.teste import MensageiroTeste
from testes.apoio import (item, nova_empresa, novo_cliente, novo_membro, receber, vender)


class Formatos(SimpleTestCase):
    def test_dinheiro_e_quantidade(self):
        for texto, valor in {"28,90": "28.90", "1.234,56": "1234.56", "1.500": "1500",
                             "R$ 5": "5", "12.5": "12.5"}.items():
            self.assertEqual(ler_dinheiro(texto), D(valor))
        self.assertEqual(ler_quantidade("0,350"), D("0.350"))
        self.assertEqual(ler_quantidade("1.500"), D("1.5"))
        for ruim in ["", "0", "-1", "nan", "inf", "1,234", "1e5", "abc", "9999999999"]:
            with self.assertRaises(RegraVioladaError, msg=ruim):
                ler_dinheiro(ruim)

    def test_documentos(self):
        self.assertEqual(limpar_cpf("529.982.247-25"), "52998224725")
        self.assertEqual(limpar_cnpj("11.222.333/0001-81"), "11222333000181")
        # Exemplo com letras publicado pela Receita Federal.
        self.assertEqual(limpar_cnpj("12.ABC.345/01DE-35"), "12ABC34501DE35")
        self.assertEqual(limpar_telefone("(88) 98888-7777"), "5588988887777")
        for f, ruim in [(limpar_cpf, "52998224724"), (limpar_cpf, "11111111111"),
                        (limpar_cnpj, "12ABC34501DE34"), (limpar_telefone, "8888")]:
            with self.assertRaises(ValidationError):
                f(ruim)

    def test_vencimento(self):
        c = Configuracao(dia_vencimento=10, dias_minimos_vencimento=5)
        self.assertEqual(c.vencimento_para(dt.date(2026, 11, 3)), dt.date(2026, 11, 10))
        self.assertEqual(c.vencimento_para(dt.date(2026, 12, 8)), dt.date(2027, 1, 10))
        self.assertEqual(c.vencimento_para(dt.date(2027, 2, 1), 31), dt.date(2027, 2, 28))


class Base(TestCase):
    def setUp(self):
        self.dono = nova_empresa()
        self.empresa = self.dono.empresa
        self.atendente = novo_membro(self.empresa, "atendente", "at@a.test")
        self.maria = novo_cliente(self.dono)

    def recusa(self, trecho, f, *a, **kw):
        with self.assertRaises(RegraVioladaError) as c:
            f(*a, **kw)
        self.assertIn(trecho, str(c.exception))
        return c.exception


class FluxoDaMaria(Base):
    def test_exemplo_da_modelagem(self):
        fuso = self.empresa.fuso
        dia = lambda m, d: dt.datetime(2025, m, d, 12, tzinfo=fuso)
        self.empresa.config.dias_atraso_bloqueio = 9999
        self.empresa.config.save()
        f101 = vender(self.dono, self.maria, ocorrido_em=dia(11, 3), itens=[
            item("28,90"), item("8,50", "2", "Feijão 1kg"),
            item("45,90", "0,350", "Mussarela", "kg")])
        self.assertEqual(f101.total, D("61.97"))
        f102 = vender(self.dono, self.maria, "120,00", ocorrido_em=dia(11, 12))
        f103 = vender(self.dono, self.maria, "80,00", ocorrido_em=dia(11, 20))
        self.assertEqual(saldo_devedor(self.maria), D("261.97"))
        receber(self.dono, self.maria, "100,00")
        saldo = lambda f: Parcela.objects.com_saldo().get(fiado=f).saldo
        self.assertEqual([saldo(f) for f in (f101, f102, f103)], [0, D("81.97"), 80])
        receber(self.dono, self.maria, "15,00", motivo="devolucao", fiado_id=f103.pk)
        self.assertEqual(saldo_devedor(self.maria), D("146.97"))
        self.assertEqual(situacao(f101), "quitado")
        self.assertEqual(situacao(f102), "vencido")
        self.assertEqual(saldo_vencido(self.maria), D("146.97"))


class RegrasDoFiado(Base):
    def test_somas_batem(self):
        f = vender(self.dono, self.maria, itens=[item("33,33", "3"), item("0,01")],
                   vencimentos=[self.empresa.hoje() + dt.timedelta(days=30 * n) for n in (1, 2, 3)])
        self.assertEqual(f.total, D("100.00"))
        self.assertEqual(sum(i.total for i in f.itens.all()), f.total)
        self.assertEqual([p.valor for p in f.parcelas.all()], [D("33.34"), D("33.33"), D("33.33")])

    def test_envio_repetido(self):
        chave = uuid.uuid4()
        a = vender(self.dono, self.maria, chave_envio=chave)
        self.assertEqual(a.pk, vender(self.dono, self.maria, chave_envio=chave).pk)
        b = receber(self.dono, self.maria, "5", chave_envio=chave)
        self.assertEqual(b.pk, receber(self.dono, self.maria, "5", chave_envio=chave).pk)
        self.assertEqual((Fiado.objects.count(), Baixa.objects.count()), (1, 1))

    def test_limite_so_gerente_libera(self):
        erro = self.recusa("Passa do limite", vender, self.atendente, self.maria, "400,01")
        self.assertTrue(erro.liberavel)
        self.recusa("Passa do limite", vender, self.atendente, self.maria, "400,01",
                    motivo_liberacao="cliente antigo")
        f = vender(self.dono, self.maria, "400,01", motivo_liberacao="cliente antigo")
        self.assertEqual(f.liberado_por, self.dono)

    def test_whatsapp_precisa_estar_confirmado(self):
        ze = novo_cliente(self.dono, cpf="11144477735", telefone_confirmado_em=None)
        self.recusa("WhatsApp", vender, self.atendente, ze)

    def test_atraso_e_bloqueio(self):
        antigo = timezone.now() - dt.timedelta(days=90)
        vender(self.dono, self.maria, ocorrido_em=antigo)
        self.recusa("vencida há mais", vender, self.atendente, self.maria)
        self.maria.situacao = "bloqueado"
        self.maria.save()
        self.recusa("bloqueado", vender, self.dono, self.maria, motivo_liberacao="libera aí")

    def test_datas(self):
        amanha = timezone.now() + dt.timedelta(days=1)
        self.recusa("futuro", vender, self.dono, self.maria, ocorrido_em=amanha)
        self.recusa("atendente", vender, self.atendente, self.maria,
                    ocorrido_em=timezone.now() - dt.timedelta(days=3))

    def test_itens_obrigatorios_e_saldo_inicial(self):
        self.recusa("pelo menos um item", vender, self.dono, self.maria, itens=[], valor="50")
        self.recusa("Só um gerente", vender, self.atendente, self.maria, valor="50",
                    observacao="caderno", saldo_inicial=True)
        f = vender(self.dono, self.maria, valor="900", observacao="Caderno, pág. 12",
                   saldo_inicial=True)
        self.assertEqual((f.total, f.itens.count()), (900, 0))

    def test_autorizado(self):
        filho = self.maria.autorizados.create(nome="João", parentesco="filho", limite_por_compra=20)
        self.assertEqual(vender(self.atendente, self.maria, "20",
                                retirado_por_id=filho.pk).retirado_por, filho)
        self.recusa("João só pode", vender, self.atendente, self.maria, "20,01",
                    retirado_por_id=filho.pk)
        outra = novo_cliente(self.dono, cpf="11144477735")
        self.recusa("não está autorizada", vender, self.dono, outra, retirado_por_id=filho.pk)


class Correcoes(Base):
    def test_cancelar_e_corrigir(self):
        f = vender(self.atendente, self.maria, "50")
        b = receber(self.dono, self.maria, "10")
        self.recusa("já recebeu baixa", cancelar_fiado, membro=self.dono, fiado_id=f.pk,
                    motivo="valor errado")
        estornar_baixa(membro=self.dono, baixa_id=b.pk, motivo="cancelar fiado")
        self.assertEqual(saldo_devedor(self.maria), 50)
        cancelar_fiado(membro=self.dono, fiado_id=f.pk, motivo="valor errado")
        self.assertEqual(saldo_devedor(self.maria), 0)
        self.recusa("já está cancelado", cancelar_fiado, membro=self.dono, fiado_id=f.pk,
                    motivo="valor errado")
        novo = vender(self.dono, self.maria, "40", substitui_id=f.pk)
        self.assertEqual(novo.substitui, f)
        self.recusa("sem correção", vender, self.dono, self.maria, "40", substitui_id=f.pk)

    def test_atendente_so_desfaz_o_proprio_e_no_prazo(self):
        do_dono = vender(self.dono, self.maria)
        self.recusa("Chame o gerente", cancelar_fiado, membro=self.atendente,
                    fiado_id=do_dono.pk, motivo="errei aqui")
        cancelar_fiado(membro=self.atendente, fiado_id=vender(self.atendente, self.maria).pk,
                       motivo="errei aqui")
        self.empresa.config.minutos_desfazer = 0
        self.empresa.config.save()
        tarde = vender(self.atendente, self.maria)
        self.atendente.empresa.config.refresh_from_db()
        self.recusa("Chame o gerente", cancelar_fiado, membro=self.atendente,
                    fiado_id=tarde.pk, motivo="errei aqui")

    def test_baixa(self):
        f = vender(self.dono, self.maria, "50")
        self.recusa("passa do que está em aberto", receber, self.dono, self.maria, "50,01")
        self.recusa("Só um gerente", receber, self.atendente, self.maria, "5", motivo="desconto")
        outra = novo_cliente(self.dono, cpf="11144477735")
        self.recusa("passa do que", receber, self.dono, outra, "5", fiado_id=f.pk)
        b = receber(self.dono, self.maria, "50")
        self.assertEqual(sum(a.valor for a in b.alocacoes.all()), b.valor)

    def test_somente_leitura(self):
        self.empresa.situacao = Empresa.Situacao.SOMENTE_LEITURA
        self.empresa.save()
        self.recusa("somente leitura", vender, self.dono, self.maria)


class Catalogo(Base):
    def test_monta_sozinho_e_item_e_fotografia(self):
        f = vender(self.atendente, self.maria, itens=[item("28,90")])
        vender(self.atendente, self.maria, itens=[item("25,00", descricao=" ARROZ  5kg")])
        p = Produto.objects.get()
        self.assertEqual((p.nome, p.preco, p.origem), ("Arroz 5kg", D("28.90"), "automatico"))
        p.nome, p.preco = "Arroz Tio João 5kg", D("32")
        p.save()
        i = Item.objects.get(fiado=f)
        self.assertEqual((i.descricao, i.preco_unitario), ("Arroz 5kg", D("28.90")))
        self.assertEqual(Item.objects.exclude(fiado=f).get().preco_catalogo, D("28.90"))


class Historico(Base):
    def test_tudo_gera_evento_e_confere(self):
        f = vender(self.dono, self.maria)
        b = receber(self.dono, self.maria, "5")
        estornar_baixa(membro=self.dono, baixa_id=b.pk, motivo="lançado errado")
        cancelar_fiado(membro=self.dono, fiado_id=f.pk, motivo="lançado errado")
        self.assertEqual(list(Evento.objects.order_by("sequencia").values_list("acao", flat=True)),
                         ["EMPRESA_CRIADA", "FIADO_REGISTRADO", "BAIXA_REGISTRADA",
                          "BAIXA_ESTORNADA", "FIADO_CANCELADO"])
        self.assertIsNone(conferir(self.empresa))

    def test_banco_recusa_alterar_e_apagar(self):
        f = vender(self.dono, self.maria)
        receber(self.dono, self.maria, "5")
        for qs, campo in [(Fiado, "total"), (Item, "total"), (Parcela, "valor"), (Baixa, "valor"),
                          (Alocacao, "valor")]:
            for acao in (lambda: qs.objects.update(**{campo: 1}),
                         lambda: qs.objects.all()._raw_delete("default")):
                with self.assertRaisesMessage(Error, "só aceita inclusão"), transaction.atomic():
                    acao()
        with self.assertRaisesMessage(Error, "só aceita inclusão"), transaction.atomic():
            Evento.objects.update(acao="X")
        with self.assertRaises(TypeError):
            f.save()

    def test_adulteracao_aparece_e_privacidade_nao_quebra(self):
        vender(self.dono, self.maria)
        Evento.objects.filter(sequencia=2).update(dados=None)
        self.assertIsNone(conferir(self.empresa))
        with connection.cursor() as c:
            c.execute("SET CONSTRAINTS ALL IMMEDIATE")
            c.execute("ALTER TABLE auditoria_evento DISABLE TRIGGER so_inclusao")
            c.execute("UPDATE auditoria_evento SET dados='{\"nome\":\"outro\"}' WHERE sequencia=1")
            self.assertEqual(conferir(self.empresa), 1)
            c.execute("DELETE FROM auditoria_evento WHERE sequencia=1")
        self.assertEqual(conferir(self.empresa), 1)


@override_settings(MENSAGERIA_BACKEND="mensageria.teste.MensageiroTeste")
class ConfirmacaoDoWhatsApp(Base):
    def setUp(self):
        super().setUp()
        MensageiroTeste.enviadas.clear()
        self.maria.telefone_confirmado_em = None
        self.maria.save()

    def codigo(self):
        enviar_codigo(self.maria, self.atendente)
        texto = MensageiroTeste.enviadas[-1][1]
        return next(p for p in texto.replace(".", " ").split() if p.isdigit() and len(p) == 6)

    def test_confirma(self):
        codigo = self.codigo()
        self.assertNotIn(codigo, CodigoConfirmacao.objects.get().resumo)
        self.recusa("Aguarde", enviar_codigo, self.maria, self.atendente)
        confirmar_codigo(self.maria, codigo, self.atendente)
        self.maria.refresh_from_db()
        self.assertIsNotNone(self.maria.telefone_confirmado_em)

    def test_tentativas_contam_e_esgotam(self):
        certo = self.codigo()
        errado = "000000" if certo != "000000" else "111111"
        for _ in range(5):
            self.recusa("incorreto", confirmar_codigo, self.maria, errado, self.atendente)
        self.assertEqual(CodigoConfirmacao.objects.get().tentativas, 5)
        self.recusa("não vale mais", confirmar_codigo, self.maria, certo, self.atendente)

    def test_expira_e_muda_de_telefone(self):
        codigo = self.codigo()
        CodigoConfirmacao.objects.update(expira_em=timezone.now() - dt.timedelta(seconds=1))
        self.recusa("não vale mais", confirmar_codigo, self.maria, codigo, self.atendente)
        CodigoConfirmacao.objects.update(expira_em=timezone.now() + dt.timedelta(minutes=5))
        self.maria.telefone = "5588911112222"
        self.maria.save()
        self.recusa("não vale mais", confirmar_codigo, self.maria, codigo, self.atendente)


class Equipe(Base):
    def test_sempre_sobra_um_dono(self):
        self.recusa("pelo menos um dono", alterar_membro, self.dono, papel="gerente",
                    ativo=True, membro=self.dono)
        self.recusa("Só o dono", alterar_membro, self.atendente, papel="dono", ativo=True,
                    membro=self.atendente)


class AoMesmoTempo(TransactionTestCase):
    """Precisa de conexões reais: é aqui que o SQLite mentiria."""

    def test_limite_e_divida_nao_passam(self):
        dono = nova_empresa()
        maria = novo_cliente(dono, limite=100)

        def em_paralelo(f, n=6):
            saida, barreira = [], threading.Barrier(n)

            def alvo():
                try:
                    barreira.wait()
                    f()
                    saida.append("ok")
                except RegraVioladaError:
                    saida.append("recusado")
                except Exception as e:  # noqa: BLE001
                    saida.append(repr(e))
                finally:
                    connection.close()
            ts = [threading.Thread(target=alvo) for _ in range(n)]
            [t.start() for t in ts]
            [t.join() for t in ts]
            return sorted(saida)

        esperado = ["ok"] + ["recusado"] * 5
        self.assertEqual(em_paralelo(lambda: vender(dono, maria, "60")), esperado)
        self.assertEqual(em_paralelo(lambda: receber(dono, maria, "60")), esperado)
        self.assertEqual(saldo_devedor(maria), 0)
        chave = uuid.uuid4()
        self.assertEqual(em_paralelo(lambda: vender(dono, maria, "60", chave_envio=chave)),
                         ["ok"] * 6)
        self.assertEqual(Fiado.objects.count(), 2)
        self.assertIsNone(conferir(dono.empresa))
