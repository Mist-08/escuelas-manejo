from django.contrib import admin
from django.utils.html import format_html

from .models import Clase, Compra, HistorialClase, Paquete, Vehiculo


@admin.register(Paquete)
class PaqueteAdmin(admin.ModelAdmin):
    list_display = [
        "nombre",
        "escuela",
        "tipo",
        "clases_teoricas",
        "clases_practicas",
        "precio",
        "activo",
    ]
    list_filter = ["tipo", "activo", "escuela"]
    search_fields = ["nombre", "escuela__nombre"]
    list_editable = ["activo"]


@admin.register(Vehiculo)
class VehiculoAdmin(admin.ModelAdmin):
    list_display = [
        "vista_foto",
        "placas",
        "marca",
        "modelo",
        "anio",
        "tipo",
        "escuela",
        "en_mantenimiento",
    ]
    list_display_links = ["vista_foto", "placas"]
    list_filter = ["tipo", "en_mantenimiento", "escuela"]
    search_fields = ["placas", "marca", "modelo", "escuela__nombre"]
    readonly_fields = ["miniatura", "vista_foto"]
    list_select_related = ["escuela"]

    @admin.display(description="Foto")
    def vista_foto(self, vehiculo):
        """Miniatura en la lista y en el formulario del admin (tema 4.5)."""
        if not vehiculo.miniatura:
            return "—"
        return format_html(
            '<img src="{}" alt="" width="64" height="44" style="object-fit:cover;border-radius:6px">',
            vehiculo.miniatura.url,
        )


@admin.register(Compra)
class CompraAdmin(admin.ModelAdmin):
    list_display = [
        "paquete",
        "alumno",
        "escuela",
        "tipo_vehiculo",
        "precio",
        "estado",
        "creada",
    ]
    list_filter = ["estado", "tipo_vehiculo", "escuela"]
    search_fields = ["alumno__email", "paquete__nombre", "sesion_stripe"]
    readonly_fields = ["creada", "pagada", "sesion_stripe"]


class HistorialInline(admin.TabularInline):
    model = HistorialClase
    extra = 0
    readonly_fields = ["usuario", "de_estado", "a_estado", "comentario", "fecha"]
    can_delete = False


@admin.register(Clase)
class ClaseAdmin(admin.ModelAdmin):
    list_display = ["inicio", "alumno", "instructor", "vehiculo", "estado"]
    list_filter = ["estado", "tipo_vehiculo", "escuela"]
    search_fields = ["alumno__email", "instructor__email", "vehiculo__placas"]
    date_hierarchy = "inicio"
    list_select_related = ["alumno", "instructor", "vehiculo"]
    inlines = [HistorialInline]
