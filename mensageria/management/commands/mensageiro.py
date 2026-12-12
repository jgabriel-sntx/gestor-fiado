import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from cobranca.servicos import gerar_lembretes
from mensageria.fila import marcar_interrompidas, processar_uma

PAUSA = 3  # segundos entre mensagens


class Command(BaseCommand):
    help = "Entrega a fila de WhatsApp e gera os lembretes de cobrança. Deixe sempre ligado."

    def add_arguments(self, parser):
        parser.add_argument("--uma-vez", action="store_true",
                            help="Esvazia a fila e termina, em vez de ficar ligado.")

    def handle(self, *args, uma_vez, **options):
        proxima_regua = 0
        self.stdout.write("Mensageiro ligado. Ctrl+C para parar.")
        try:
            while True:
                close_old_connections()
                if time.monotonic() >= proxima_regua:
                    marcar_interrompidas()
                    gerar_lembretes()
                    proxima_regua = time.monotonic() + 300
                m = processar_uma()
                if m:
                    self.stdout.write(f"{m.get_tipo_display()}: {m.get_situacao_display()}"
                                      + (f" ({m.erro})" if m.erro else ""))
                elif uma_vez:
                    return
                if not uma_vez:
                    time.sleep(PAUSA)
        except KeyboardInterrupt:
            pass
