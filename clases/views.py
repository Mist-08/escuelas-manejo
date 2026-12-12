from django.contrib import messages
from django.shortcuts import redirect
from django.views import View
from django.views.generic import CreateView, DetailView, ListView, UpdateView
from django.views.generic.detail import SingleObjectMixin

from escuelas.mixins import MiembroEscuelaMixin
from escuelas.models import Rol

from .forms import FormularioPaquete, FormularioVehiculo
from .models import Paquete, Vehiculo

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
        else:
            vehiculo.en_mantenimiento = entrar
            vehiculo.save(update_fields=["en_mantenimiento"])
            if entrar:
                messages.warning(request, f"{vehiculo} quedó en mantenimiento y no se puede agendar.")
            else:
                messages.success(request, f"{vehiculo} está disponible otra vez.")
        return redirect(vehiculo)
