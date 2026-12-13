"""Directorio público de escuelas: búsqueda sin acentos, filtros combinables y paginación."""

from decimal import Decimal, InvalidOperation

from django.db.models import Count, OuterRef, Q, Subquery
from django.shortcuts import get_object_or_404
from django.views.generic import DetailView, ListView

from clases.models import Paquete, TipoVehiculo, Vehiculo

from .cache import version_directorio
from .models import Escuela, Membresia, Rol


def precio_maximo(texto):
    try:
        valor = Decimal(texto)
    except (InvalidOperation, TypeError):
        return None
    return valor if valor.is_finite() and valor >= 0 else None


class VistaDirectorio(ListView):
    template_name = "escuelas/directorio.html"
    context_object_name = "escuelas"
    paginate_by = 9

    def get_queryset(self):
        activos = Paquete.objects.filter(activo=True)
        escuelas = Escuela.objects.filter(estado=Escuela.Estado.APROBADA).annotate(
            precio_desde=Subquery(
                activos.filter(escuela=OuterRef("pk"))
                .order_by("precio")
                .values("precio")[:1]
            ),
        )
        datos = self.request.GET
        texto = datos.get("q", "").strip()
        if texto:
            escuelas = escuelas.filter(
                Q(nombre__unaccent__icontains=texto)
                | Q(direccion__unaccent__icontains=texto)
                | Q(descripcion__unaccent__icontains=texto)
                | Q(
                    pk__in=activos.filter(nombre__unaccent__icontains=texto).values(
                        "escuela"
                    )
                )
            )
        if datos.get("transmision") in TipoVehiculo.values:
            flota = Vehiculo.objects.filter(
                tipo=datos["transmision"], en_mantenimiento=False
            )
            escuelas = escuelas.filter(pk__in=flota.values("escuela"))
        if datos.get("tipo") in Paquete.Tipo.values:
            escuelas = escuelas.filter(
                pk__in=activos.filter(tipo=datos["tipo"]).values("escuela")
            )
        maximo = precio_maximo(datos.get("precio_max"))
        if maximo is not None:
            escuelas = escuelas.filter(
                pk__in=activos.filter(precio__lte=maximo).values("escuela")
            )
        return escuelas.order_by("nombre")

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto.update(
            version=version_directorio(),
            transmisiones=TipoVehiculo.choices,
            tipos=Paquete.Tipo.choices,
            filtrando=any(
                self.request.GET.get(k)
                for k in ["q", "transmision", "tipo", "precio_max"]
            ),
        )
        return contexto


class VistaEscuelaPublica(DetailView):
    template_name = "escuelas/escuela_publica.html"
    context_object_name = "escuela"

    def get_object(self, queryset=None):
        return get_object_or_404(
            Escuela, slug=self.kwargs["slug"], estado=Escuela.Estado.APROBADA
        )

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        escuela = self.object
        contexto["paquetes"] = escuela.paquetes.filter(activo=True)
        contexto["flota"] = dict(
            escuela.vehiculos.filter(en_mantenimiento=False)
            .values_list("tipo")
            .annotate(total=Count("id"))
        )
        contexto["instructores"] = Membresia.objects.filter(
            escuela=escuela, rol=Rol.INSTRUCTOR
        ).count()
        contexto["es_miembro"] = (
            self.request.user.is_authenticated
            and escuela.membresias.filter(usuario=self.request.user).exists()
        )
        return contexto
