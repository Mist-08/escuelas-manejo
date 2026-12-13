"""Panel de indicadores de cada escuela por mes, calculado con annotate y aggregate."""

import calendar
from datetime import date, datetime, time, timedelta

from django.db.models import Count, Q, Sum
from django.utils import timezone
from django.views.generic import TemplateView

from escuelas.mixins import MiembroEscuelaMixin
from escuelas.models import Membresia, Rol
from examen.models import Intento

from .models import Clase, Compra, Vehiculo
from .reglas import HORA_APERTURA, HORA_CIERRE

OCUPAN = [Clase.Estado.AGENDADA, Clase.Estado.TOMADA, Clase.Estado.CANCELADA_TARDE]


def periodo(texto):
    """'2026-12' → (1 de diciembre, 1 de enero) en hora local. Si no es válido, el mes actual."""
    try:
        anio, mes = (int(parte) for parte in texto.split("-"))
        primero = date(anio, mes, 1)
    except (AttributeError, ValueError):
        hoy = timezone.localdate()
        primero = hoy.replace(day=1)
    siguiente = (primero + timedelta(days=32)).replace(day=1)
    zona = timezone.get_current_timezone()
    return (
        primero,
        datetime.combine(primero, time(), zona),
        datetime.combine(siguiente, time(), zona),
    )


class VistaIndicadores(MiembroEscuelaMixin, TemplateView):
    roles = [Rol.DIRECCION]
    template_name = "clases/indicadores.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        primero, desde, hasta = periodo(self.request.GET.get("mes"))
        en_mes = Q(inicio__gte=desde, inicio__lt=hasta)
        clases = Clase.objects.filter(en_mes, escuela=self.escuela)
        resumen = clases.aggregate(
            total=Count("id"),
            **{
                estado: Count("id", filter=Q(estado=estado))
                for estado in Clase.Estado.values
            },
        )
        ingresos = Compra.objects.filter(
            escuela=self.escuela,
            estado=Compra.Estado.PAGADA,
            pagada__gte=desde,
            pagada__lt=hasta,
        ).aggregate(
            total=Sum("precio", default=0),
            compras=Count("id"),
            tarjeta=Sum("precio", filter=Q(metodo=Compra.Metodo.TARJETA), default=0),
            oxxo=Sum("precio", filter=Q(metodo=Compra.Metodo.OXXO), default=0),
        )
        examen = Intento.objects.filter(
            escuela=self.escuela, inicio__gte=desde, inicio__lt=hasta
        ).aggregate(
            intentos=Count("id"), aprobados=Count("id", filter=Q(aprobado=True))
        )

        en_mes_instructor = Q(
            usuario__clases_como_instructor__escuela=self.escuela,
            usuario__clases_como_instructor__inicio__gte=desde,
            usuario__clases_como_instructor__inicio__lt=hasta,
        )
        por_instructor = (
            Membresia.objects.filter(escuela=self.escuela, rol=Rol.INSTRUCTOR)
            .select_related("usuario")
            .annotate(
                tomadas=Count(
                    "usuario__clases_como_instructor",
                    filter=en_mes_instructor
                    & Q(usuario__clases_como_instructor__estado=Clase.Estado.TOMADA),
                ),
                agendadas=Count(
                    "usuario__clases_como_instructor",
                    filter=en_mes_instructor
                    & Q(usuario__clases_como_instructor__estado=Clase.Estado.AGENDADA),
                ),
                canceladas=Count(
                    "usuario__clases_como_instructor",
                    filter=en_mes_instructor
                    & Q(
                        usuario__clases_como_instructor__estado__in=[
                            Clase.Estado.CANCELADA,
                            Clase.Estado.CANCELADA_TARDE,
                        ]
                    ),
                ),
            )
            .order_by("-tomadas", "usuario__email")
        )

        dias = calendar.monthrange(primero.year, primero.month)[1]
        horas_del_mes = dias * (HORA_CIERRE - HORA_APERTURA)
        por_vehiculo = list(
            Vehiculo.objects.filter(escuela=self.escuela)
            .annotate(
                horas=Count(
                    "clases",
                    filter=Q(
                        clases__inicio__gte=desde,
                        clases__inicio__lt=hasta,
                        clases__estado__in=OCUPAN,
                    ),
                )
            )
            .order_by("-horas", "placas")
        )
        for vehiculo in por_vehiculo:
            vehiculo.uso = round(100 * vehiculo.horas / horas_del_mes, 1)

        contexto.update(
            mes=primero,
            mes_anterior=(primero - timedelta(days=1)).strftime("%Y-%m"),
            mes_siguiente=(primero + timedelta(days=32)).strftime("%Y-%m"),
            resumen=resumen,
            ingresos=ingresos,
            examen=examen,
            alumnos_nuevos=Membresia.objects.filter(
                escuela=self.escuela, rol=Rol.ALUMNO, desde__gte=desde, desde__lt=hasta
            ).count(),
            por_instructor=por_instructor,
            por_vehiculo=por_vehiculo,
            horas_del_mes=horas_del_mes,
            maximo_instructor=max(
                [i.tomadas + i.agendadas for i in por_instructor] + [1]
            ),
        )
        return contexto
