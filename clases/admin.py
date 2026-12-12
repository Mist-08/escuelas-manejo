from django.contrib import admin

from .models import Paquete, Vehiculo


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
