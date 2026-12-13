from django.contrib import messages
from django.db import transaction
from django.db.models import Prefetch
from django.shortcuts import redirect
from django.views import View
from django.views.generic import DetailView, ListView, TemplateView
from django.views.generic.edit import CreateView, UpdateView

from escuelas.mixins import MiembroEscuelaMixin
from escuelas.models import Rol

from .forms import FormularioPregunta, FormularioTema, Opciones
from .models import (
    CALIFICACION_MINIMA,
    HORAS_ENTRE_INTENTOS,
    MAXIMO_INTENTOS,
    MINUTOS_POR_INTENTO,
    PREGUNTAS_POR_TEMA,
    Intento,
    Opcion,
    Pregunta,
)
from .reglas import (
    ExamenNoDisponible,
    entregar_intento,
    iniciar_intento,
    motivo_para_no_iniciar,
)

AUTORES = [Rol.DIRECCION, Rol.INSTRUCTOR]


class VistaExamen(MiembroEscuelaMixin, TemplateView):
    """El alumno ve sus intentos; el personal, los resultados de todos."""

    template_name = "examen/inicio.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto.update(
            maximo_intentos=MAXIMO_INTENTOS,
            minutos=MINUTOS_POR_INTENTO,
            horas_entre=HORAS_ENTRE_INTENTOS,
            minima=CALIFICACION_MINIMA,
            por_tema=PREGUNTAS_POR_TEMA,
        )
        intentos = Intento.objects.filter(escuela=self.escuela)
        if self.membresia.rol == Rol.ALUMNO:
            propios = list(intentos.filter(alumno=self.request.user).order_by("numero"))
            contexto["intentos"] = propios
            contexto["en_curso"] = next((i for i in propios if i.en_curso), None)
            contexto["motivo"] = motivo_para_no_iniciar(propios)
        else:
            contexto["resultados"] = intentos.select_related("alumno").order_by(
                "-inicio"
            )[:100]
        return contexto


class VistaIniciarIntento(MiembroEscuelaMixin, View):
    roles = [Rol.ALUMNO]

    def post(self, request, *args, **kwargs):
        try:
            intento = iniciar_intento(request.user, self.escuela)
        except ExamenNoDisponible as error:
            messages.error(request, str(error))
            return redirect("examen", slug=self.escuela.slug)
        return redirect("intento", slug=self.escuela.slug, pk=intento.pk)


class VistaIntento(MiembroEscuelaMixin, DetailView):
    """Solo el alumno dueño del intento lo ve: el de otro alumno responde 404."""

    model = Intento
    roles = [Rol.ALUMNO]
    template_name = "examen/intento.html"
    context_object_name = "intento"

    def get_queryset(self):
        return super().get_queryset().filter(alumno=self.request.user)

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["respuestas"] = self.object.respuestas.select_related(
            "pregunta__tema", "opcion"
        ).prefetch_related(
            Prefetch("pregunta__opciones", queryset=Opcion.objects.order_by("?"))
        )
        contexto["minima"] = CALIFICACION_MINIMA
        return contexto

    def post(self, request, *args, **kwargs):
        intento = self.get_object()
        elegidas = {
            clave.removeprefix("pregunta_"): valor
            for clave, valor in request.POST.items()
            if clave.startswith("pregunta_")
        }
        try:
            intento, a_tiempo = entregar_intento(intento.pk, elegidas)
        except ExamenNoDisponible as error:
            messages.error(request, str(error))
            return redirect("intento", slug=self.escuela.slug, pk=intento.pk)
        if not a_tiempo:
            messages.error(
                request, "Se acabó el tiempo: el intento se entregó tarde y no cuenta."
            )
        elif intento.aprobado:
            messages.success(
                request,
                f"¡Aprobaste con {intento.calificacion}! Ya puedes agendar clases prácticas.",
            )
        else:
            messages.warning(
                request,
                f"Obtuviste {intento.calificacion}. Necesitas {CALIFICACION_MINIMA} para aprobar.",
            )
        return redirect("intento", slug=self.escuela.slug, pk=intento.pk)


class VistaPreguntas(MiembroEscuelaMixin, ListView):
    model = Pregunta
    roles = AUTORES
    template_name = "examen/preguntas.html"
    context_object_name = "preguntas"

    def get_queryset(self):
        return (
            super().get_queryset().select_related("tema").prefetch_related("opciones")
        )

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["temas"] = self.escuela.temas.all()
        contexto["form_tema"] = FormularioTema(escuela=self.escuela)
        return contexto


class VistaNuevoTema(MiembroEscuelaMixin, View):
    roles = AUTORES

    def post(self, request, *args, **kwargs):
        form = FormularioTema(request.POST, escuela=self.escuela)
        if form.is_valid():
            form.save()
            messages.success(request, f"Tema {form.instance.nombre} agregado.")
        else:
            messages.error(
                request,
                " ".join(form.errors.get("nombre", ["Revisa el nombre del tema."])),
            )
        return redirect("preguntas", slug=self.escuela.slug)


class PreguntaConOpcionesMixin:
    model = Pregunta
    form_class = FormularioPregunta
    template_name = "examen/form_pregunta.html"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["escuela"] = self.escuela
        return kwargs

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        if "opciones" not in kwargs:
            contexto["opciones"] = Opciones(instance=self.object)
        return contexto

    def post(self, request, *args, **kwargs):
        self.object = self.get_object() if "pk" in kwargs else None
        form = self.get_form()
        opciones = Opciones(request.POST, instance=form.instance)
        if form.is_valid() and opciones.is_valid():
            with transaction.atomic():
                self.object = form.save()
                opciones.instance = self.object
                # Primero las que dejan de ser correctas, para no chocar con la restricción.
                opciones.save(commit=False)
                for opcion in sorted(
                    opciones.new_objects + [o for o, _ in opciones.changed_objects],
                    key=lambda o: o.correcta,
                ):
                    opcion.save()
            messages.success(request, "Pregunta guardada.")
            return redirect("preguntas", slug=self.escuela.slug)
        return self.render_to_response(
            self.get_context_data(form=form, opciones=opciones)
        )


# `roles` va en cada vista: si estuviera en el mixin de arriba, el `roles = None`
# de MiembroEscuelaMixin lo taparía (una prueba lo detectó).
class VistaNuevaPregunta(MiembroEscuelaMixin, PreguntaConOpcionesMixin, CreateView):
    roles = AUTORES


class VistaEditarPregunta(MiembroEscuelaMixin, PreguntaConOpcionesMixin, UpdateView):
    roles = AUTORES
