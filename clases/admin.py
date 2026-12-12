from django.contrib import admin

from .models import Clase, Compra, HistorialClase, Paquete, Vehiculo


@admin.register(Paquete)
class PaqueteAdmin(admin.ModelAdmin):
    list_display = ["nombre", "escuela", "tipo", "clases_teoricas", "clases_practicas", "precio", "activo"]
    list_filter = ["tipo", "activo", "escuela"]
    search_fields = ["nombre", "escuela__nombre"]
    list_editable = ["activo"]


@admin.register(Vehiculo)
class VehiculoAdmin(admin.ModelAdmin):
    list_display = ["placas", "marca", "modelo", "anio", "tipo", "escuela", "en_mantenimiento"]
    list_filter = ["tipo", "en_mantenimiento", "escuela"]
    search_fields = ["placas", "marca", "modelo", "escuela__nombre"]
    readonly_fields = ["miniatura"]


@admin.register(Compra)
class CompraAdmin(admin.ModelAdmin):
    list_display = ["paquete", "alumno", "escuela", "tipo_vehiculo", "precio", "estado", "creada"]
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
