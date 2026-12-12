from django.apps import AppConfig


class ComprovacaoConfig(AppConfig):
    name = "comprovacao"

    def ready(self):
        from auditoria.models import evento_registrado
        from comprovacao.servicos import ao_registrar_evento
        evento_registrado.connect(ao_registrar_evento)
