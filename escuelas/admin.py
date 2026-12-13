from django.contrib import admin, messages
from django.utils.html import format_html

from .models import Escuela, Invitacion, Membresia


class MembresiaInline(admin.TabularInline):
    model = Membresia
    extra = 0
    autocomplete_fields = ["usuario"]


class InvitacionInline(admin.TabularInline):
    model = Invitacion
    extra = 0
    fields = ["correo", "rol", "invitada_por", "creada", "aceptada"]
    readonly_fields = ["creada", "aceptada"]
    autocomplete_fields = ["invitada_por"]


@admin.register(Escuela)
class EscuelaAdmin(admin.ModelAdmin):
    list_display = ["vista_logo", "nombre", "dueno", "estado", "creada"]
    list_display_links = ["vista_logo", "nombre"]
    list_filter = ["estado", "creada"]
    search_fields = ["nombre", "slug", "dueno__email"]
    readonly_fields = ["slug", "miniatura", "vista_logo", "creada"]
    autocomplete_fields = ["dueno"]
    inlines = [MembresiaInline, InvitacionInline]
    actions = ["aprobar"]

    @admin.action(
        description="Aprobar las escuelas seleccionadas", permissions=["aprobar"]
    )
    def aprobar(self, request, queryset):
        total = queryset.filter(estado=Escuela.Estado.PENDIENTE).update(
            estado=Escuela.Estado.APROBADA
        )
        self.message_user(request, f"Escuelas aprobadas: {total}.", messages.SUCCESS)

    @admin.display(description="Logo")
    def vista_logo(self, escuela):
        """Miniatura en la lista y en el formulario del admin (tema 4.5)."""
        if not escuela.miniatura:
            return "—"
        return format_html(
            '<img src="{}" alt="" width="48" height="48" style="object-fit:cover;border-radius:6px">',
            escuela.miniatura.url,
        )

    def has_aprobar_permission(self, request):
        return request.user.has_perm("escuelas.aprobar_escuela")


@admin.register(Membresia)
class MembresiaAdmin(admin.ModelAdmin):
    list_display = ["usuario", "escuela", "rol", "desde"]
    list_filter = ["rol", "escuela"]
    search_fields = ["usuario__email", "escuela__nombre"]
    autocomplete_fields = ["usuario", "escuela"]


@admin.register(Invitacion)
class InvitacionAdmin(admin.ModelAdmin):
    list_display = ["correo", "escuela", "rol", "creada", "aceptada"]
    list_filter = ["rol", "escuela", ("aceptada", admin.EmptyFieldListFilter)]
    search_fields = ["correo", "escuela__nombre"]
    readonly_fields = ["id", "creada", "aceptada", "aceptada_por"]
    autocomplete_fields = ["escuela", "invitada_por"]
