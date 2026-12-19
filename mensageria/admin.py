from django.contrib import admin

from empresas.admin import SoLeitura
from mensageria.models import Mensagem


@admin.register(Mensagem)
class MensagemAdmin(SoLeitura, admin.ModelAdmin):
    """Para acompanhar entregas. O texto e o telefone ficam de fora: são dados do cliente."""

    list_display = ["criada_em", "empresa", "tipo", "situacao", "tentativas", "erro"]
    list_filter = ["situacao", "tipo", "empresa"]
    fields = ["empresa", "tipo", "situacao", "tentativas", "erro", "criada_em", "enviada_em",
              "entregue_em", "lida_em"]
    readonly_fields = fields
    date_hierarchy = "criada_em"
    list_select_related = ["empresa"]

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser
