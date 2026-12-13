"""Compra de paquetes con Stripe Checkout (tarjeta y OXXO) y su webhook.

El monto siempre sale del paquete guardado en la base de datos, nunca del formulario.
El webhook es el único que marca una compra como pagada.
"""

import logging

import stripe
from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.views.generic import DetailView, ListView
from django.views.generic.detail import SingleObjectMixin

from escuelas.correos import enviar_aviso
from escuelas.mixins import MiembroEscuelaMixin
from escuelas.models import Rol

from .models import Compra, Paquete, TipoVehiculo

DIAS_PARA_PAGAR_OXXO = 2

registro = logging.getLogger(__name__)


def cliente_stripe():
    return stripe.StripeClient(settings.STRIPE_SECRET_KEY)


class VistaComprarPaquete(MiembroEscuelaMixin, SingleObjectMixin, View):
    model = Paquete
    roles = [Rol.ALUMNO]

    def get_queryset(self):
        # Un paquete inactivo no se puede comprar aunque se conozca su UUID.
        return super().get_queryset().filter(activo=True)

    def post(self, request, *args, **kwargs):
        paquete = self.get_object()
        tipo = request.POST.get("tipo_vehiculo", "")
        if paquete.clases_practicas:
            if tipo not in TipoVehiculo.values:
                messages.error(
                    request,
                    "Elige si tus clases prácticas serán en estándar o automático.",
                )
                return redirect("paquetes", slug=self.escuela.slug)
        else:
            tipo = ""
        compra = Compra.objects.create(
            escuela=self.escuela,
            alumno=request.user,
            paquete=paquete,
            tipo_vehiculo=tipo,
            precio=paquete.precio,
            clases_teoricas=paquete.clases_teoricas,
            clases_practicas=paquete.clases_practicas,
        )
        descripcion = f"{paquete.get_tipo_display()}: "
        descripcion += ", ".join(
            texto
            for texto in [
                (
                    f"{paquete.clases_teoricas} teóricas"
                    if paquete.clases_teoricas
                    else ""
                ),
                (
                    f"{paquete.clases_practicas} prácticas ({TipoVehiculo(tipo).label.lower()})"
                    if tipo
                    else ""
                ),
            ]
            if texto
        )
        detalle = request.build_absolute_uri(compra.get_absolute_url())
        try:
            sesion = cliente_stripe().v1.checkout.sessions.create(
                params={
                    "mode": "payment",
                    # Desde la API 2026-09-30 de Stripe, `payment_method_types` ya no existe en
                    # Checkout: `allowed_payment_method_types` limita a tarjeta y OXXO (los que
                    # estén activos en el Dashboard de la cuenta).
                    "allowed_payment_method_types": ["card", "oxxo"],
                    "payment_method_options": {
                        "oxxo": {"expires_after_days": DIAS_PARA_PAGAR_OXXO}
                    },
                    "line_items": [
                        {
                            "price_data": {
                                "currency": "mxn",
                                "unit_amount": int(compra.precio * 100),
                                "product_data": {
                                    "name": f"{paquete.nombre} · {self.escuela.nombre}",
                                    "description": descripcion,
                                },
                            },
                            "quantity": 1,
                        }
                    ],
                    "customer_email": request.user.email,
                    "client_reference_id": str(compra.pk),
                    "metadata": {
                        "compra": str(compra.pk),
                        "escuela": self.escuela.slug,
                    },
                    "success_url": detalle + "?session_id={CHECKOUT_SESSION_ID}",
                    "cancel_url": detalle + "?cancelado=1",
                }
            )
        except stripe.StripeError as error:
            registro.warning(
                "Stripe rechazó la sesión de la compra %s: %s", compra.pk, error
            )
            compra.estado = Compra.Estado.CANCELADA
            compra.save(update_fields=["estado"])
            messages.error(
                request,
                "No pudimos conectar con el servicio de pagos. Intenta más tarde.",
            )
            return redirect("paquetes", slug=self.escuela.slug)
        compra.sesion_stripe = sesion.id
        compra.save(update_fields=["sesion_stripe"])
        return redirect(sesion.url)


class ComprasVisiblesMixin:
    """El alumno ve sus compras; recepción y dirección, todas las de la escuela."""

    model = Compra
    roles = [Rol.ALUMNO, Rol.RECEPCION, Rol.DIRECCION]

    def get_queryset(self):
        compras = super().get_queryset().select_related("paquete", "alumno")
        if self.membresia.rol == Rol.ALUMNO:
            return compras.filter(alumno=self.request.user)
        return compras


class VistaCompras(MiembroEscuelaMixin, ComprasVisiblesMixin, ListView):
    roles = ComprasVisiblesMixin.roles
    template_name = "clases/compras.html"
    context_object_name = "compras"
    paginate_by = 20

    def get_queryset(self):
        compras = super().get_queryset()
        estado = self.request.GET.get("estado")
        if estado in Compra.Estado.values:
            compras = compras.filter(estado=estado)
        return compras

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["estados"] = Compra.Estado.choices
        return contexto


class VistaDetalleCompra(MiembroEscuelaMixin, ComprasVisiblesMixin, DetailView):
    roles = ComprasVisiblesMixin.roles
    template_name = "clases/detalle_compra.html"
    context_object_name = "compra"

    def get(self, request, *args, **kwargs):
        respuesta = super().get(request, *args, **kwargs)
        compra = self.object
        if request.GET.get("cancelado") and compra.estado == Compra.Estado.PENDIENTE:
            messages.warning(
                request,
                "No se completó el pago y no se te cobró nada. Si la tarjeta fue rechazada, "
                "puedes intentar con otra o pagar en OXXO.",
            )
        return respuesta


def marcar_pagada(sesion_id, metodo):
    """Solo cambia compras pendientes: si Stripe repite el evento, no pasa nada dos veces."""
    cambiadas = Compra.objects.filter(
        sesion_stripe=sesion_id, estado=Compra.Estado.PENDIENTE
    ).update(estado=Compra.Estado.PAGADA, pagada=timezone.now(), metodo=metodo)
    if cambiadas:
        compra = Compra.objects.select_related("alumno", "paquete", "escuela").get(
            sesion_stripe=sesion_id
        )
        enviar_aviso(
            "pago_confirmado",
            [compra.alumno.email],
            {
                "compra": compra,
                "escuela": compra.escuela,
                "url": settings.SITIO_URL.rstrip("/")
                + reverse("clases", args=[compra.escuela.slug]),
            },
        )
    return cambiadas


@csrf_exempt
@require_POST
def webhook_stripe(request):
    try:
        evento = cliente_stripe().construct_event(
            request.body,
            request.headers.get("Stripe-Signature", ""),
            settings.STRIPE_WEBHOOK_SECRET,
        )
    except (ValueError, stripe.SignatureVerificationError):
        return HttpResponseBadRequest()

    sesion = evento.data.object
    if evento.type == "checkout.session.completed":
        if sesion.payment_status == "paid":
            marcar_pagada(sesion.id, Compra.Metodo.TARJETA)
        else:
            # OXXO: se generó la ficha, pero el dinero llega después.
            Compra.objects.filter(
                sesion_stripe=sesion.id, estado=Compra.Estado.PENDIENTE
            ).update(metodo=Compra.Metodo.OXXO)
    elif evento.type == "checkout.session.async_payment_succeeded":
        marcar_pagada(sesion.id, Compra.Metodo.OXXO)
    elif evento.type in (
        "checkout.session.async_payment_failed",
        "checkout.session.expired",
    ):
        Compra.objects.filter(
            sesion_stripe=sesion.id, estado=Compra.Estado.PENDIENTE
        ).update(estado=Compra.Estado.CANCELADA)
    return HttpResponse()
