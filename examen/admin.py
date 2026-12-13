from django.contrib import admin

from .models import Intento, Opcion, Pregunta, Respuesta, Tema


class OpcionInline(admin.TabularInline):
    model = Opcion
    extra = 0


class RespuestaInline(admin.TabularInline):
    model = Respuesta
    extra = 0
    fields = ["orden", "pregunta", "opcion"]
    readonly_fields = fields
    can_delete = False


@admin.register(Tema)
class TemaAdmin(admin.ModelAdmin):
    list_display = ["nombre", "escuela"]
    list_filter = ["escuela"]
    search_fields = ["nombre"]


@admin.register(Pregunta)
class PreguntaAdmin(admin.ModelAdmin):
    list_display = ["texto", "tema", "escuela", "activa"]
    list_filter = ["activa", "escuela", "tema"]
    search_fields = ["texto"]
    inlines = [OpcionInline]


@admin.register(Intento)
class IntentoAdmin(admin.ModelAdmin):
    list_display = ["alumno", "escuela", "numero", "inicio", "calificacion", "aprobado"]
    list_filter = ["aprobado", "escuela"]
    search_fields = ["alumno__email"]
    readonly_fields = [
        "inicio",
        "limite",
        "entregado",
        "aciertos",
        "total",
        "calificacion",
        "aprobado",
    ]
    inlines = [RespuestaInline]
