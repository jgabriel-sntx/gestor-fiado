"""Painel do administrador da plataforma: lojas, contas e entregas.

Fiados, pagamentos, clientes e textos das mensagens ficam de fora de propósito: são da loja,
e quanto menos dado pessoal a plataforma enxerga, melhor para a LGPD.
"""
from django.contrib import admin, messages
from django.db import transaction
from django.db.models import Count, Exists, OuterRef

from auditoria.models import registrar_evento
from empresas.models import Contador, Empresa, Membro
from mensageria.models import SessaoWhatsApp

admin.site.site_header = "Gestor de Fiado: plataforma"
admin.site.site_title = "Plataforma"
admin.site.index_title = "Administração geral"


class SoLeitura:
    def has_add_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class MembroInline(SoLeitura, admin.TabularInline):
    model = Membro
    fields = ["usuario", "email", "papel", "ativo"]
    readonly_fields = fields
    extra = 0

    @admin.display(description="E-mail")
    def email(self, obj):
        return obj.usuario.email


def _mudar_situacao(request, empresas, situacao):
    alteradas = 0
    for empresa in empresas:
        with transaction.atomic():
            contador = Contador.travar(empresa)
            empresa.refresh_from_db()
            if empresa.situacao == situacao:
                continue
            antes, empresa.situacao = empresa.situacao, situacao
            empresa.save(update_fields=["situacao"])
            registrar_evento(contador, "SITUACAO_ALTERADA_PELA_PLATAFORMA", empresa, None, {
                "antes": antes, "depois": situacao, "por": request.user.email})
            alteradas += 1
    messages.success(request, f"{alteradas} loja(s) atualizada(s).")


@admin.register(Empresa)
class EmpresaAdmin(admin.ModelAdmin):
    list_display = ["nome_fantasia", "documento", "cidade", "uf", "situacao", "clientes",
                    "equipe", "whatsapp", "criada_em"]
    list_filter = ["situacao", "segmento", "uf"]
    search_fields = ["nome_fantasia", "razao_social", "documento", "membros__usuario__email"]
    ordering = ["-criada_em"]
    actions = ["somente_leitura", "reativar"]
    inlines = [MembroInline]
    readonly_fields = ["nome_fantasia", "razao_social", "tipo_documento", "documento", "telefone",
                       "segmento", "fuso_horario", "situacao", "endereco", "criada_em"]
    fields = readonly_fields

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            n_clientes=Count("clientes", distinct=True),
            n_membros=Count("membros", distinct=True),
            tem_sessao=Exists(SessaoWhatsApp.objects.filter(empresa=OuterRef("pk"))))

    def has_add_permission(self, request):
        return False  # a loja se cadastra sozinha, com o código de convite

    def has_delete_permission(self, request, obj=None):
        return False  # o histórico financeiro não pode sumir

    @admin.display(description="Clientes", ordering="n_clientes")
    def clientes(self, obj):
        return obj.n_clientes

    @admin.display(description="Equipe", ordering="n_membros")
    def equipe(self, obj):
        return obj.n_membros

    @admin.display(description="WhatsApp", boolean=True, ordering="tem_sessao")
    def whatsapp(self, obj):
        return obj.tem_sessao

    @admin.action(description="Pôr em somente leitura (suspender)")
    def somente_leitura(self, request, queryset):
        _mudar_situacao(request, queryset, Empresa.Situacao.SOMENTE_LEITURA)

    @admin.action(description="Reativar")
    def reativar(self, request, queryset):
        _mudar_situacao(request, queryset, Empresa.Situacao.ATIVA)
