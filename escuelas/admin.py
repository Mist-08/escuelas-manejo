from django.contrib import admin, messages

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
    list_display = ["nombre", "dueno", "estado", "creada"]
    list_filter = ["estado", "creada"]
    search_fields = ["nombre", "slug", "dueno__email"]
    readonly_fields = ["slug", "miniatura", "creada"]
    autocomplete_fields = ["dueno"]
    inlines = [MembresiaInline, InvitacionInline]
    actions = ["aprobar"]

    @admin.action(description="Aprobar las escuelas seleccionadas", permissions=["aprobar"])
    def aprobar(self, request, queryset):
        total = queryset.filter(estado=Escuela.Estado.PENDIENTE).update(
            estado=Escuela.Estado.APROBADA
        )
        self.message_user(request, f"Escuelas aprobadas: {total}.", messages.SUCCESS)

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
