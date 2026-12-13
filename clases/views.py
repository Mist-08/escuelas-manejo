from datetime import date, timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import (
    Count,
    Exists,
    IntegerField,
    Min,
    OuterRef,
    Q,
    Subquery,
    Sum,
    Value,
)
from django.db.models.functions import Coalesce
from django.shortcuts import redirect
from django.utils import timezone
from django.views import View
from django.views.generic import CreateView, DetailView, FormView, ListView, UpdateView
from django.views.generic.detail import SingleObjectMixin

from escuelas.mixins import MiembroEscuelaMixin
from escuelas.models import Membresia, Rol
from examen.models import Intento
from examen.reglas import aprobo_examen

from . import reglas
from .forms import (
    FormularioAgendar,
    FormularioHorario,
    FormularioPaquete,
    FormularioVehiculo,
)
from .models import Clase, Compra, Paquete, TipoVehiculo, Vehiculo

PERSONAL = [Rol.DIRECCION, Rol.RECEPCION, Rol.INSTRUCTOR]


class FormularioDeEscuelaMixin:
    """Pasa la escuela al formulario y la asigna al objeto nuevo."""

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["escuela"] = self.escuela
        return kwargs


# Paquetes


class VistaPaquetes(MiembroEscuelaMixin, ListView):
    model = Paquete
    template_name = "clases/paquetes.html"
    context_object_name = "paquetes"

    def get_queryset(self):
        paquetes = super().get_queryset()
        if self.membresia.rol != Rol.DIRECCION:
            paquetes = paquetes.filter(activo=True)
        return paquetes


class VistaNuevoPaquete(MiembroEscuelaMixin, FormularioDeEscuelaMixin, CreateView):
    model = Paquete
    form_class = FormularioPaquete
    roles = [Rol.DIRECCION]
    template_name = "clases/form_paquete.html"

    def form_valid(self, form):
        messages.success(self.request, f"Paquete {form.instance.nombre} creado.")
        super().form_valid(form)
        return redirect("paquetes", slug=self.escuela.slug)


class VistaEditarPaquete(MiembroEscuelaMixin, FormularioDeEscuelaMixin, UpdateView):
    model = Paquete
    form_class = FormularioPaquete
    roles = [Rol.DIRECCION]
    template_name = "clases/form_paquete.html"

    def form_valid(self, form):
        messages.success(self.request, f"Paquete {form.instance.nombre} actualizado.")
        super().form_valid(form)
        return redirect("paquetes", slug=self.escuela.slug)


# Vehículos


class VistaVehiculos(MiembroEscuelaMixin, ListView):
    model = Vehiculo
    roles = PERSONAL
    template_name = "clases/vehiculos.html"
    context_object_name = "vehiculos"


class VistaDetalleVehiculo(MiembroEscuelaMixin, DetailView):
    model = Vehiculo
    roles = PERSONAL
    template_name = "clases/detalle_vehiculo.html"
    context_object_name = "vehiculo"


class VistaNuevoVehiculo(MiembroEscuelaMixin, FormularioDeEscuelaMixin, CreateView):
    model = Vehiculo
    form_class = FormularioVehiculo
    roles = [Rol.DIRECCION]
    template_name = "clases/form_vehiculo.html"

    def form_valid(self, form):
        messages.success(self.request, f"Vehículo {form.instance.placas} registrado.")
        return super().form_valid(form)


class VistaEditarVehiculo(MiembroEscuelaMixin, FormularioDeEscuelaMixin, UpdateView):
    model = Vehiculo
    form_class = FormularioVehiculo
    roles = [Rol.DIRECCION]
    template_name = "clases/form_vehiculo.html"

    def form_valid(self, form):
        messages.success(self.request, f"Vehículo {form.instance.placas} actualizado.")
        return super().form_valid(form)


class VistaMantenimiento(MiembroEscuelaMixin, SingleObjectMixin, View):
    """Dirección o recepción mandan un vehículo a mantenimiento o lo regresan."""

    model = Vehiculo
    roles = [Rol.DIRECCION, Rol.RECEPCION]

    def post(self, request, *args, **kwargs):
        vehiculo = self.get_object()
        entrar = request.POST.get("accion") == "entrar"
        if vehiculo.en_mantenimiento == entrar:
            messages.info(request, "El vehículo ya estaba en ese estado.")
        elif entrar:
            afectadas = reglas.vehiculo_a_mantenimiento(vehiculo, request.user)
            messages.warning(
                request,
                f"{vehiculo} quedó en mantenimiento y no se puede agendar. "
                f"Clases por reprogramar: {len(afectadas)}.",
            )
        else:
            vehiculo.en_mantenimiento = False
            vehiculo.save(update_fields=["en_mantenimiento"])
            messages.success(request, f"{vehiculo} está disponible otra vez.")
        return redirect(vehiculo)


# Clases


class ClasesVisiblesMixin:
    """El alumno solo ve sus clases, el instructor las que imparte; recepción y
    dirección, todas las de la escuela. Cualquier otra responde 404."""

    model = Clase

    def get_queryset(self):
        clases = (
            super().get_queryset().select_related("alumno", "instructor", "vehiculo")
        )
        rol = self.membresia.rol
        if rol == Rol.ALUMNO:
            return clases.filter(alumno=self.request.user)
        if rol == Rol.INSTRUCTOR:
            return clases.filter(instructor=self.request.user)
        return clases


class VistaClases(MiembroEscuelaMixin, ClasesVisiblesMixin, ListView):
    template_name = "clases/lista_clases.html"
    context_object_name = "clases"
    paginate_by = 20

    def get_queryset(self):
        clases = super().get_queryset()
        estado = self.request.GET.get("estado")
        if estado in Clase.Estado.values:
            clases = clases.filter(estado=estado)
        texto = self.request.GET.get("q", "").strip()
        if texto:
            # Sin acentos ni mayúsculas: "jose" encuentra a "José".
            clases = clases.filter(
                Q(alumno__email__unaccent__icontains=texto)
                | Q(alumno__first_name__unaccent__icontains=texto)
                | Q(alumno__last_name__unaccent__icontains=texto)
                | Q(instructor__email__unaccent__icontains=texto)
                | Q(vehiculo__placas__icontains=texto)
                | Q(vehiculo__marca__unaccent__icontains=texto)
                | Q(vehiculo__modelo__unaccent__icontains=texto)
            )
        if self.request.GET.get("cuando") == "pasadas":
            return clases.filter(inicio__lt=timezone.now()).order_by("-inicio")
        if self.request.GET.get("cuando") != "todas":
            clases = clases.filter(inicio__gte=timezone.now() - timedelta(hours=1))
        return clases.order_by("inicio")

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["estados"] = Clase.Estado.choices
        if self.membresia.rol == Rol.ALUMNO:
            contexto["saldo"] = reglas.saldo(self.request.user, self.escuela)
            contexto["aprobo"] = aprobo_examen(self.request.user, self.escuela)
        return contexto


class VistaAgendar(MiembroEscuelaMixin, FormView):
    roles = [Rol.ALUMNO, Rol.RECEPCION]
    form_class = FormularioAgendar
    template_name = "clases/agendar.html"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs.update(escuela=self.escuela, membresia=self.membresia)
        return kwargs

    def get_initial(self):
        manana = timezone.localdate() + timedelta(days=1)
        return {
            "fecha": self.request.GET.get("fecha") or manana,
            "tipo": self.request.GET.get("tipo") or self.tipo_sugerido(),
        }

    def tipo_sugerido(self):
        if self.membresia.rol == Rol.ALUMNO:
            for tipo, datos in reglas.saldo(self.request.user, self.escuela).items():
                if datos["disponibles"] > 0:
                    return tipo
        return TipoVehiculo.ESTANDAR

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        inicial = self.get_initial()
        try:
            fecha = date.fromisoformat(str(inicial["fecha"]))
        except ValueError:
            fecha = timezone.localdate() + timedelta(days=1)
        tipo = (
            inicial["tipo"]
            if inicial["tipo"] in TipoVehiculo.values
            else TipoVehiculo.ESTANDAR
        )
        contexto["fecha"] = fecha
        contexto["tipo"] = TipoVehiculo(tipo)
        contexto["disponibilidad"] = reglas.disponibilidad(self.escuela, fecha, tipo)
        if self.membresia.rol == Rol.ALUMNO:
            contexto["saldo"] = reglas.saldo(self.request.user, self.escuela)
            contexto["aprobo"] = aprobo_examen(self.request.user, self.escuela)
        return contexto

    def form_valid(self, form):
        alumno = form.cleaned_data.get("alumno") or self.request.user
        try:
            clase = reglas.agendar(
                self.escuela,
                alumno,
                form.cleaned_data["tipo"],
                form.cleaned_data["inicio"],
                self.request.user,
                instructor=form.cleaned_data["instructor"],
            )
        except reglas.ReglaRota as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(
            self.request, "Clase agendada. Te enviamos la confirmación por correo."
        )
        return redirect(clase)


class VistaDetalleClase(MiembroEscuelaMixin, ClasesVisiblesMixin, DetailView):
    template_name = "clases/detalle_clase.html"
    context_object_name = "clase"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        clase, usuario = self.object, self.request.user
        contexto["historial"] = clase.historial.select_related("usuario")
        abierta = clase.estado in (Clase.Estado.AGENDADA, Clase.Estado.POR_REPROGRAMAR)
        contexto["puede_cancelar"] = abierta and reglas.puede_cancelar(
            clase, self.membresia, usuario
        )
        contexto["puede_reprogramar"] = (
            clase.estado == Clase.Estado.POR_REPROGRAMAR
            and reglas.puede_reprogramar(clase, self.membresia, usuario)
        )
        contexto["puede_marcar"] = (
            clase.estado == Clase.Estado.AGENDADA
            and clase.inicio <= timezone.now()
            and reglas.puede_marcar_tomada(clase, self.membresia, usuario)
        )
        contexto[
            "cancelacion_tardia"
        ] = clase.estado == Clase.Estado.AGENDADA and clase.inicio - timezone.now() < timedelta(
            hours=reglas.HORAS_PARA_CANCELAR
        )
        return contexto


class AccionClaseMixin(
    MiembroEscuelaMixin, ClasesVisiblesMixin, SingleObjectMixin, View
):
    """POST sobre una clase visible: la regla decide; PermissionError se vuelve 403."""

    def accion(self, clase):
        raise NotImplementedError

    def post(self, request, *args, **kwargs):
        clase = self.get_object()
        try:
            mensaje = self.accion(clase)
        except PermissionError:
            raise PermissionDenied("Tu rol no permite este cambio.")
        except reglas.ReglaRota as error:
            messages.error(request, str(error))
        else:
            messages.success(request, mensaje)
        return redirect(clase)


class VistaCancelarClase(AccionClaseMixin):
    def accion(self, clase):
        comentario = self.request.POST.get("comentario", "").strip()[:300]
        clase = reglas.cancelar(clase, self.request.user, self.membresia, comentario)
        if clase.estado == Clase.Estado.CANCELADA_TARDE:
            return "Clase cancelada con menos de 24 horas: cuenta como tomada."
        return "Clase cancelada. La clase regresó a tu saldo."


class VistaClaseTomada(AccionClaseMixin):
    def accion(self, clase):
        comentario = self.request.POST.get("comentario", "").strip()[:300]
        reglas.marcar_tomada(clase, self.request.user, self.membresia, comentario)
        return "Clase marcada como tomada."


class VistaReprogramar(
    MiembroEscuelaMixin, ClasesVisiblesMixin, SingleObjectMixin, FormView
):
    form_class = FormularioHorario
    template_name = "clases/reprogramar.html"
    context_object_name = "clase"

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        return super().post(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["escuela"] = self.escuela
        return kwargs

    def get_initial(self):
        return {"fecha": timezone.localdate() + timedelta(days=1)}

    def form_valid(self, form):
        try:
            clase = reglas.reprogramar(
                self.object,
                form.cleaned_data["inicio"],
                self.request.user,
                self.membresia,
                instructor=form.cleaned_data["instructor"],
            )
        except PermissionError:
            raise PermissionDenied("Tu rol no permite reprogramar esta clase.")
        except reglas.ReglaRota as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, "Clase reprogramada.")
        return redirect(clase)


class VistaInstructores(MiembroEscuelaMixin, ListView):
    model = Membresia
    roles = [Rol.DIRECCION, Rol.RECEPCION]
    template_name = "clases/instructores.html"
    context_object_name = "instructores"

    def get_queryset(self):
        ahora = timezone.now()
        inicio_mes = timezone.localtime(ahora).replace(
            day=1, hour=0, minute=0, second=0, microsecond=0
        )
        de_la_escuela = Q(usuario__clases_como_instructor__escuela=self.escuela)
        return (
            super()
            .get_queryset()
            .filter(rol=Rol.INSTRUCTOR)
            .select_related("usuario")
            .annotate(
                proximas=Count(
                    "usuario__clases_como_instructor",
                    filter=de_la_escuela
                    & Q(
                        usuario__clases_como_instructor__estado=Clase.Estado.AGENDADA,
                        usuario__clases_como_instructor__inicio__gte=ahora,
                    ),
                ),
                tomadas_mes=Count(
                    "usuario__clases_como_instructor",
                    filter=de_la_escuela
                    & Q(
                        usuario__clases_como_instructor__estado=Clase.Estado.TOMADA,
                        usuario__clases_como_instructor__inicio__gte=inicio_mes,
                    ),
                ),
            )
            .order_by("usuario__email")
        )


def _total(consulta, campo):
    """Subconsulta que suma o cuenta por alumno, sin una consulta por fila."""
    return Coalesce(
        Subquery(
            consulta.values("alumno").annotate(total=campo).values("total")[:1],
            output_field=IntegerField(),
        ),
        Value(0),
    )


class VistaAlumnos(MiembroEscuelaMixin, ListView):
    """Avance de cada alumno: examen, prácticas compradas, tomadas y disponibles, y su próxima clase."""

    model = Membresia
    roles = [Rol.DIRECCION, Rol.RECEPCION, Rol.INSTRUCTOR]
    template_name = "clases/alumnos.html"
    context_object_name = "alumnos"
    paginate_by = 20

    def get_queryset(self):
        ahora = timezone.now()
        del_alumno = {"escuela": self.escuela, "alumno": OuterRef("usuario")}
        compras = Compra.objects.filter(estado=Compra.Estado.PAGADA, **del_alumno)
        clases = Clase.objects.filter(**del_alumno)
        consulta = (
            super()
            .get_queryset()
            .filter(rol=Rol.ALUMNO)
            .select_related("usuario")
            .annotate(
                compradas=_total(compras, Sum("clases_practicas")),
                consumidas=_total(
                    clases.filter(estado__in=reglas.CONSUMEN), Count("id")
                ),
                tomadas=_total(clases.filter(estado=Clase.Estado.TOMADA), Count("id")),
                intentos=_total(Intento.objects.filter(**del_alumno), Count("id")),
                aprobado=Exists(Intento.objects.filter(aprobado=True, **del_alumno)),
                proxima=Subquery(
                    clases.filter(estado=Clase.Estado.AGENDADA, inicio__gte=ahora)
                    .values("alumno")
                    .annotate(primera=Min("inicio"))
                    .values("primera")[:1]
                ),
            )
            .order_by("usuario__first_name", "usuario__last_name", "usuario__username")
        )
        texto = self.request.GET.get("q", "").strip()
        if texto:
            consulta = consulta.filter(
                Q(usuario__first_name__unaccent__icontains=texto)
                | Q(usuario__last_name__unaccent__icontains=texto)
                | Q(usuario__email__icontains=texto)
            )
        if self.request.GET.get("examen") == "aprobado":
            consulta = consulta.filter(aprobado=True)
        elif self.request.GET.get("examen") == "pendiente":
            consulta = consulta.filter(aprobado=False)
        return consulta

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        for membresia_alumno in contexto["alumnos"]:
            membresia_alumno.disponibles = (
                membresia_alumno.compradas - membresia_alumno.consumidas
            )
            membresia_alumno.avance = (
                round(100 * membresia_alumno.tomadas / membresia_alumno.compradas)
                if membresia_alumno.compradas
                else 0
            )
        contexto["q"] = self.request.GET.get("q", "")
        contexto["examen"] = self.request.GET.get("examen", "")
        return contexto
