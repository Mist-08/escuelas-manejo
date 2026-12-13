from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    FormView,
    ListView,
    TemplateView,
)

from .correos import enviar_aviso
from .forms import FormularioEscuela, FormularioInvitacion
from .mixins import MiembroEscuelaMixin
from .models import Escuela, Invitacion, Membresia, Rol


class VistaMisEscuelas(LoginRequiredMixin, TemplateView):
    template_name = "escuelas/mis_escuelas.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        usuario = self.request.user
        contexto["membresias"] = (
            Membresia.objects.filter(
                usuario=usuario, escuela__estado=Escuela.Estado.APROBADA
            )
            .select_related("escuela")
            .order_by("escuela__nombre")
        )
        contexto["en_revision"] = usuario.escuelas_propias.exclude(
            estado=Escuela.Estado.APROBADA
        )
        return contexto


class VistaRegistrarEscuela(LoginRequiredMixin, CreateView):
    model = Escuela
    form_class = FormularioEscuela
    template_name = "escuelas/registrar.html"

    @transaction.atomic
    def form_valid(self, form):
        form.instance.dueno = self.request.user
        self.object = form.save()
        Membresia.objects.create(
            usuario=self.request.user, escuela=self.object, rol=Rol.DIRECCION
        )
        messages.success(
            self.request,
            f"Registramos {self.object}. Te avisaremos por correo cuando la plataforma la apruebe.",
        )
        return redirect("mis_escuelas")


class VistaEscuelasPendientes(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    permission_required = "escuelas.aprobar_escuela"
    template_name = "escuelas/pendientes.html"
    context_object_name = "escuelas"

    def get_queryset(self):
        return Escuela.objects.filter(estado=Escuela.Estado.PENDIENTE).select_related(
            "dueno"
        )


class VistaDecidirEscuela(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "escuelas.aprobar_escuela"

    def post(self, request, pk):
        with transaction.atomic():
            escuela = get_object_or_404(Escuela.objects.select_for_update(), pk=pk)
            if escuela.estado != Escuela.Estado.PENDIENTE:
                messages.error(request, f"{escuela} ya se había revisado.")
                return redirect("escuelas_pendientes")
            decision = request.POST.get("decision")
            motivo = request.POST.get("motivo", "").strip()[:200]
            if decision == "aprobar":
                escuela.estado = Escuela.Estado.APROBADA
            elif decision == "rechazar" and motivo:
                escuela.estado = Escuela.Estado.RECHAZADA
                escuela.motivo_rechazo = motivo
            else:
                messages.error(request, "Para rechazar una escuela escribe el motivo.")
                return redirect("escuelas_pendientes")
            escuela.save(update_fields=["estado", "motivo_rechazo"])
        enviar_aviso(
            "escuela_revisada",
            [escuela.dueno.email],
            {
                "escuela": escuela,
                "url": request.build_absolute_uri(escuela.get_absolute_url()),
            },
        )
        messages.success(request, f"{escuela}: {escuela.get_estado_display().lower()}.")
        return redirect("escuelas_pendientes")


class VistaPanelEscuela(MiembroEscuelaMixin, TemplateView):
    """Inicio de cada escuela: cada rol ve primero lo que necesita."""

    template_name = "escuelas/panel.html"

    def get_context_data(self, **kwargs):
        from clases import reglas
        from clases.models import Clase
        from examen.reglas import aprobo_examen

        contexto = super().get_context_data(**kwargs)
        usuario, rol = self.request.user, self.membresia.rol
        proximas = Clase.objects.filter(
            escuela=self.escuela,
            estado__in=[Clase.Estado.AGENDADA, Clase.Estado.POR_REPROGRAMAR],
            inicio__gte=timezone.now() - timedelta(hours=1),
        ).select_related("alumno", "instructor", "vehiculo")
        if rol == Rol.ALUMNO:
            contexto["saldo"] = reglas.saldo(usuario, self.escuela)
            contexto["aprobo"] = aprobo_examen(usuario, self.escuela)
            proximas = proximas.filter(alumno=usuario)
        elif rol == Rol.INSTRUCTOR:
            proximas = proximas.filter(instructor=usuario)
        else:
            contexto["por_reprogramar"] = proximas.filter(
                estado=Clase.Estado.POR_REPROGRAMAR
            ).count()
        contexto["proximas"] = proximas.order_by("inicio")[:5]
        return contexto


class VistaMiembros(MiembroEscuelaMixin, ListView):
    model = Membresia
    roles = [Rol.DIRECCION, Rol.RECEPCION]
    template_name = "escuelas/miembros.html"
    context_object_name = "membresias"

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .select_related("usuario")
            .order_by("rol", "usuario__email")
        )

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["invitaciones"] = self.escuela.invitaciones.filter(
            aceptada__isnull=True
        ).select_related("invitada_por")
        contexto["form"] = FormularioInvitacion(
            escuela=self.escuela, membresia=self.membresia
        )
        return contexto


class VistaInvitar(MiembroEscuelaMixin, FormView):
    roles = [Rol.DIRECCION, Rol.RECEPCION]
    form_class = FormularioInvitacion
    template_name = "escuelas/invitar.html"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs.update(escuela=self.escuela, membresia=self.membresia)
        return kwargs

    def form_valid(self, form):
        invitacion = form.save(commit=False)
        invitacion.escuela = self.escuela
        invitacion.invitada_por = self.request.user
        invitacion.save()
        enviar_aviso(
            "invitacion",
            [invitacion.correo],
            {
                "invitacion": invitacion,
                "url": self.request.build_absolute_uri(invitacion.get_absolute_url()),
            },
        )
        messages.success(self.request, f"Enviamos la invitación a {invitacion.correo}.")
        return redirect("miembros", slug=self.escuela.slug)


class VistaCancelarInvitacion(MiembroEscuelaMixin, SuccessMessageMixin, DeleteView):
    """Cancela una invitación pendiente: su enlace deja de servir.

    Dirección cancela cualquiera; recepción, solo las de alumnos (las únicas que puede enviar).
    Una invitación ya aceptada no se toca: responde 404.
    """

    model = Invitacion
    roles = [Rol.DIRECCION, Rol.RECEPCION]
    template_name = "escuelas/cancelar_invitacion.html"
    context_object_name = "invitacion"

    def get_queryset(self):
        pendientes = super().get_queryset().filter(aceptada__isnull=True)
        if self.membresia.rol == Rol.RECEPCION:
            pendientes = pendientes.filter(rol=Rol.ALUMNO)
        return pendientes

    def get_success_message(self, cleaned_data):
        return f"Cancelamos la invitación a {self.object.correo}."

    def get_success_url(self):
        return reverse("miembros", args=[self.escuela.slug])


class VistaAceptarInvitacion(LoginRequiredMixin, DetailView):
    model = Invitacion
    template_name = "escuelas/invitacion.html"
    context_object_name = "invitacion"

    def get_queryset(self):
        return Invitacion.objects.select_related("escuela", "invitada_por")

    def problema(self, invitacion):
        """Motivo por el que este usuario no puede aceptarla, o None."""
        if invitacion.usada:
            return "Esta invitación ya se usó."
        if invitacion.vencida:
            return "Esta invitación ya venció. Pide a la escuela que te envíe otra."
        if invitacion.escuela.estado != Escuela.Estado.APROBADA:
            return "Esta escuela no está activa."
        if invitacion.correo.lower() != self.request.user.email.lower():
            return "Esta invitación es para otro correo. Inicia sesión con la cuenta invitada."
        if invitacion.escuela.membresias.filter(usuario=self.request.user).exists():
            return "Ya eres miembro de esta escuela."
        return None

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["problema"] = self.problema(self.object)
        return contexto

    def post(self, request, pk):
        with transaction.atomic():
            invitacion = get_object_or_404(
                Invitacion.objects.select_for_update().select_related("escuela"), pk=pk
            )
            problema = self.problema(invitacion)
            if problema:
                messages.error(request, problema)
                return redirect(invitacion)
            Membresia.objects.create(
                usuario=request.user, escuela=invitacion.escuela, rol=invitacion.rol
            )
            invitacion.aceptada = timezone.now()
            invitacion.aceptada_por = request.user
            invitacion.save(update_fields=["aceptada", "aceptada_por"])
        messages.success(
            request,
            f"Ya eres parte de {invitacion.escuela} como {invitacion.get_rol_display().lower()}.",
        )
        return redirect(
            reverse("panel_escuela", kwargs={"slug": invitacion.escuela.slug})
        )
