from django.contrib import admin

from contas.models import Usuario


@admin.register(Usuario)
class UsuarioAdmin(admin.ModelAdmin):
    list_display = ["email", "nome", "lojas", "email_confirmado_em", "last_login", "is_active",
                    "is_staff"]
    list_filter = ["is_active", "is_staff"]
    search_fields = ["email", "nome"]
    ordering = ["-date_joined"]
    fields = ["email", "nome", "is_active", "email_confirmado_em", "last_login", "date_joined"]
    readonly_fields = ["email", "nome", "email_confirmado_em", "last_login", "date_joined"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="Lojas")
    def lojas(self, obj):
        return ", ".join(f"{m.empresa} ({m.get_papel_display()})" for m in obj.membros.all())

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("membros__empresa")
