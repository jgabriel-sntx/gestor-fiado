import getpass

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from empresas.models import Membro
from mensageria.conexao import conectar, link_publico, sincronizar_modelos
from mensageria.models import ContaWhatsApp
from mensageria.oficial import ErroMeta, chamar


class Command(BaseCommand):
    help = "Liga o número de uma loja à API oficial do WhatsApp. Ver docs/whatsapp-oficial.md."

    def add_arguments(self, parser):
        parser.add_argument("dono", help="E-mail do dono da loja.")
        parser.add_argument("--telefone-id", help="Identificação do número de telefone, na Meta.")
        parser.add_argument("--conta-id", help="Identificação da conta do WhatsApp Business.")
        parser.add_argument("--registrar", action="store_true",
                            help="Registra um número próprio. Pede um PIN de 6 números.")
        parser.add_argument("--testar", metavar="55DDDNUMERO",
                            help="Envia a mensagem padrão da Meta (hello_world) a este celular.")

    def handle(self, *args, dono, telefone_id, conta_id, registrar, testar, **options):
        if not settings.META_TOKEN:
            raise CommandError("Preencha META_TOKEN no .env.")
        empresas = [m.empresa for m in Membro.objects.filter(
            usuario__email=dono.lower(), papel="dono", ativo=True).select_related("empresa")]
        if len(empresas) != 1:
            raise CommandError(f"{dono} é dono de {len(empresas)} lojas. Precisa ser só uma.")
        try:
            self.executar(empresas[0], telefone_id, conta_id, registrar, testar)
        except ErroMeta as erro:
            raise CommandError(f"A Meta recusou (erro {erro.codigo}): {erro}") from erro
        except (OSError, ValueError) as erro:
            raise CommandError(f"Não consegui falar com a Meta: {erro}") from erro

    def executar(self, empresa, telefone_id, conta_id, registrar, testar):
        if telefone_id and conta_id:
            if not (telefone_id.isdigit() and conta_id.isdigit()):
                raise CommandError("As identificações da Meta só têm números.")
            if (ContaWhatsApp.objects.filter(telefone_id=telefone_id)
                    .exclude(empresa=empresa).exists()):
                raise CommandError("Este número já está ligado a outra loja.")
            conta = conectar(empresa, telefone_id, conta_id)
        else:
            conta = ContaWhatsApp.objects.filter(empresa=empresa).first()
            if conta is None:
                raise CommandError("Na primeira vez, informe --telefone-id e --conta-id.")
        self.stdout.write(f"{empresa} usa o número {conta.numero} ({conta.nome}).")

        if registrar:
            pin = getpass.getpass("Crie um PIN de 6 números (guarde bem): ")
            chamar(f"{conta.telefone_id}/register", {"messaging_product": "whatsapp", "pin": pin})
            self.stdout.write("Número registrado.")
        if testar:
            chamar(f"{conta.telefone_id}/messages", {
                "messaging_product": "whatsapp", "to": f"+{testar.lstrip('+')}",
                "type": "template",
                "template": {"name": "hello_world", "language": {"code": "en_US"}}})
            self.stdout.write("Mensagem padrão aceita pela Meta. Confira o celular.")
            return
        if not link_publico():
            self.stdout.write("Conexão pronta. Os modelos não foram criados: SITE_URL precisa "
                              "ser um endereço https público. Ajuste e rode de novo.")
            return
        chamar(f"{conta.conta_id}/subscribed_apps", {})
        self.stdout.write("Avisos de entrega ligados. Modelos:")
        for nome, situacao in sincronizar_modelos(conta).items():
            self.stdout.write(f"  {nome}: {situacao}")
