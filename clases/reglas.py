"""Reglas de la agenda. Todo se calcula y se valida en el servidor.

- Cada clase necesita un instructor y un vehículo libres a esa hora, y el vehículo
  debe ser de la transmisión que eligió el alumno al comprar.
- No hay clases prácticas hasta aprobar el examen teórico.
- Cada alumno toma máximo 2 prácticas por día.
- Cancelar con menos de 24 horas cuenta como clase tomada.
- Un vehículo en mantenimiento no se puede agendar, y sus clases agendadas
  quedan por reprogramar.
- Las clases disponibles son las compradas (pagadas) menos las consumidas.
"""

from datetime import datetime, time, timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Count, Sum
from django.utils import timezone

from escuelas.correos import enviar_aviso
from escuelas.models import Membresia, Rol
from examen.reglas import aprobo_examen

from .models import Clase, Compra, HistorialClase, TipoVehiculo, Vehiculo

HORA_APERTURA = 7  # primera clase a las 7:00
HORA_CIERRE = 20  # la última empieza a las 19:00 y termina a las 20:00
MAXIMO_POR_DIA = 2
HORAS_PARA_CANCELAR = 24

# Estados que gastan una clase del saldo.
CONSUMEN = [
    Clase.Estado.AGENDADA,
    Clase.Estado.POR_REPROGRAMAR,
    Clase.Estado.TOMADA,
    Clase.Estado.CANCELADA_TARDE,
]
# Estados que cuentan para el máximo de 2 por día.
CUENTAN_EN_EL_DIA = [
    Clase.Estado.AGENDADA,
    Clase.Estado.TOMADA,
    Clase.Estado.CANCELADA_TARDE,
]


class ReglaRota(Exception):
    pass


# Saldo


def saldo(alumno, escuela):
    """{transmisión: {"compradas", "consumidas", "disponibles"}} y las teóricas compradas."""
    compradas = dict(
        Compra.objects.filter(
            escuela=escuela, alumno=alumno, estado=Compra.Estado.PAGADA
        )
        .exclude(tipo_vehiculo="")
        .values_list("tipo_vehiculo")
        .annotate(total=Sum("clases_practicas"))
    )
    consumidas = dict(
        Clase.objects.filter(escuela=escuela, alumno=alumno, estado__in=CONSUMEN)
        .values_list("tipo_vehiculo")
        .annotate(total=Count("id"))
    )
    resultado = {}
    for tipo in TipoVehiculo.values:
        if tipo in compradas or tipo in consumidas:
            resultado[tipo] = {
                "compradas": compradas.get(tipo, 0),
                "consumidas": consumidas.get(tipo, 0),
                "disponibles": compradas.get(tipo, 0) - consumidas.get(tipo, 0),
            }
    return resultado


def disponibles(alumno, escuela, tipo):
    return saldo(alumno, escuela).get(tipo, {}).get("disponibles", 0)


# Horarios


def horas_del_dia(fecha):
    zona = timezone.get_current_timezone()
    return [
        datetime.combine(fecha, time(hora), tzinfo=zona)
        for hora in range(HORA_APERTURA, HORA_CIERRE)
    ]


def instructores(escuela):
    return Membresia.objects.filter(escuela=escuela, rol=Rol.INSTRUCTOR).select_related(
        "usuario"
    )


def disponibilidad(escuela, fecha, tipo, ahora=None):
    """Para cada hora del día: instructores libres y cuántos vehículos libres del tipo."""
    ahora = ahora or timezone.now()
    horas = horas_del_dia(fecha)
    ocupadas = Clase.objects.filter(
        escuela=escuela, estado=Clase.Estado.AGENDADA, inicio__in=horas
    ).values_list("inicio", "instructor_id", "vehiculo_id")
    instructores_ocupados, vehiculos_ocupados = {}, {}
    for inicio, instructor_id, vehiculo_id in ocupadas:
        instructores_ocupados.setdefault(inicio, set()).add(instructor_id)
        vehiculos_ocupados.setdefault(inicio, set()).add(vehiculo_id)
    flota = set(
        Vehiculo.objects.filter(
            escuela=escuela, tipo=tipo, en_mantenimiento=False
        ).values_list("id", flat=True)
    )
    todos = [membresia.usuario for membresia in instructores(escuela)]
    resultado = []
    for hora in horas:
        libres = [
            i for i in todos if i.id not in instructores_ocupados.get(hora, set())
        ]
        vehiculos = len(flota - vehiculos_ocupados.get(hora, set()))
        resultado.append(
            {
                "hora": hora,
                "pasada": hora <= ahora,
                "instructores": libres if vehiculos else [],
                "vehiculos": vehiculos,
            }
        )
    return resultado


# Validaciones


def revisar_hora(inicio, ahora):
    local = timezone.localtime(inicio)
    if local.minute or local.second or local.microsecond:
        raise ReglaRota("Las clases empiezan en punto.")
    if not HORA_APERTURA <= local.hour < HORA_CIERRE:
        raise ReglaRota(f"Solo hay clases de {HORA_APERTURA}:00 a {HORA_CIERRE}:00.")
    if inicio <= ahora:
        raise ReglaRota("Esa hora ya pasó.")


def revisar_alumno(alumno, escuela, tipo, inicio, excluir=None):
    if not Membresia.objects.filter(
        escuela=escuela, usuario=alumno, rol=Rol.ALUMNO
    ).exists():
        raise ReglaRota("Esa persona no es alumna de la escuela.")
    if not aprobo_examen(alumno, escuela):
        raise ReglaRota("Primero hay que aprobar el examen teórico.")
    clases = Clase.objects.filter(escuela=escuela, alumno=alumno).exclude(pk=excluir)
    if excluir is None and disponibles(alumno, escuela, tipo) <= 0:
        raise ReglaRota(
            f"No te quedan clases prácticas en vehículo {TipoVehiculo(tipo).label.lower()}."
        )
    del_dia = clases.filter(
        inicio__date=timezone.localdate(inicio), estado__in=CUENTAN_EN_EL_DIA
    ).count()
    if del_dia >= MAXIMO_POR_DIA:
        raise ReglaRota(f"Máximo {MAXIMO_POR_DIA} clases prácticas por día.")
    if clases.filter(inicio=inicio, estado=Clase.Estado.AGENDADA).exists():
        raise ReglaRota("Ya tienes una clase a esa hora.")


def elegir_instructor(escuela, inicio, instructor=None):
    ocupados = Clase.objects.filter(
        escuela=escuela, inicio=inicio, estado=Clase.Estado.AGENDADA
    )
    libres = instructores(escuela).exclude(usuario__in=ocupados.values("instructor"))
    if instructor is not None:
        if not libres.filter(usuario=instructor).exists():
            raise ReglaRota("Ese instructor no está libre a esa hora.")
        return instructor
    membresia = libres.order_by("?").first()
    if membresia is None:
        raise ReglaRota("No hay instructores libres a esa hora.")
    return membresia.usuario


def elegir_vehiculo(escuela, tipo, inicio):
    ocupados = Clase.objects.filter(
        escuela=escuela, inicio=inicio, estado=Clase.Estado.AGENDADA
    )
    vehiculo = (
        Vehiculo.objects.select_for_update()
        .filter(escuela=escuela, tipo=tipo, en_mantenimiento=False)
        .exclude(pk__in=ocupados.values("vehiculo"))
        .order_by("?")
        .first()
    )
    if vehiculo is None:
        raise ReglaRota(
            f"No hay vehículos {TipoVehiculo(tipo).label.lower()}s libres a esa hora."
        )
    return vehiculo


def _bloquear_alumno(escuela, alumno):
    """Serializa las operaciones del mismo alumno: dos clics no ganan dos clases."""
    Membresia.objects.select_for_update().filter(
        escuela=escuela, usuario=alumno
    ).first()


# Acciones


def agendar(escuela, alumno, tipo, inicio, usuario, instructor=None, ahora=None):
    ahora = ahora or timezone.now()
    revisar_hora(inicio, ahora)
    try:
        with transaction.atomic():
            _bloquear_alumno(escuela, alumno)
            revisar_alumno(alumno, escuela, tipo, inicio)
            instructor = elegir_instructor(escuela, inicio, instructor)
            vehiculo = elegir_vehiculo(escuela, tipo, inicio)
            clase = Clase.objects.create(
                escuela=escuela,
                alumno=alumno,
                instructor=instructor,
                vehiculo=vehiculo,
                tipo_vehiculo=tipo,
                inicio=inicio,
            )
            HistorialClase.objects.create(
                clase=clase,
                usuario=usuario,
                a_estado=Clase.Estado.AGENDADA,
                comentario="Clase agendada.",
            )
    except IntegrityError:
        # Otra persona tomó el mismo horario en el mismo instante.
        raise ReglaRota("Ese horario se acaba de ocupar. Elige otro.")
    avisar(clase, "clase_agendada", [alumno.email, instructor.email])
    return clase


def _cambiar(clase, nuevo, usuario, comentario):
    HistorialClase.objects.create(
        clase=clase,
        usuario=usuario,
        de_estado=clase.estado,
        a_estado=nuevo,
        comentario=comentario,
    )
    clase.estado = nuevo
    clase.save(update_fields=["estado"])


def _bloquear_clase(clase):
    return (
        Clase.objects.select_for_update()
        .select_related("alumno", "instructor", "vehiculo")
        .get(pk=clase.pk)
    )


def puede_cancelar(clase, membresia, usuario):
    if membresia.rol == Rol.ALUMNO:
        return clase.alumno_id == usuario.pk
    return membresia.rol in (Rol.RECEPCION, Rol.DIRECCION)


def cancelar(clase, usuario, membresia, comentario="", ahora=None):
    """Agendada → cancelada (24 h o más antes) o cancelada tarde (menos de 24 h).
    Por reprogramar → cancelada (no es culpa del alumno)."""
    ahora = ahora or timezone.now()
    with transaction.atomic():
        clase = _bloquear_clase(clase)
        if not puede_cancelar(clase, membresia, usuario):
            raise PermissionError
        if clase.estado == Clase.Estado.POR_REPROGRAMAR:
            nuevo = Clase.Estado.CANCELADA
        elif clase.estado == Clase.Estado.AGENDADA:
            if clase.inicio <= ahora:
                raise ReglaRota("La clase ya empezó: no se puede cancelar.")
            if clase.inicio - ahora >= timedelta(hours=HORAS_PARA_CANCELAR):
                nuevo = Clase.Estado.CANCELADA
            else:
                nuevo = Clase.Estado.CANCELADA_TARDE
        else:
            raise ReglaRota(
                f"Una clase {clase.get_estado_display().lower()} no se puede cancelar."
            )
        _cambiar(clase, nuevo, usuario, comentario or "Cancelada.")
    avisar(clase, "clase_cancelada", [clase.alumno.email, clase.instructor.email])
    return clase


def puede_marcar_tomada(clase, membresia, usuario):
    if membresia.rol == Rol.INSTRUCTOR:
        return clase.instructor_id == usuario.pk
    return membresia.rol == Rol.DIRECCION


def marcar_tomada(clase, usuario, membresia, comentario="", ahora=None):
    """Agendada → tomada, solo después de que empezó."""
    ahora = ahora or timezone.now()
    with transaction.atomic():
        clase = _bloquear_clase(clase)
        if not puede_marcar_tomada(clase, membresia, usuario):
            raise PermissionError
        if clase.estado != Clase.Estado.AGENDADA:
            raise ReglaRota(
                f"Una clase {clase.get_estado_display().lower()} no se puede marcar como tomada."
            )
        if clase.inicio > ahora:
            raise ReglaRota("La clase todavía no empieza.")
        _cambiar(clase, Clase.Estado.TOMADA, usuario, comentario or "Clase impartida.")
    return clase


def puede_reprogramar(clase, membresia, usuario):
    return puede_cancelar(clase, membresia, usuario)


def reprogramar(clase, inicio, usuario, membresia, instructor=None, ahora=None):
    """Por reprogramar → agendada, con nueva hora, instructor y vehículo libres."""
    ahora = ahora or timezone.now()
    revisar_hora(inicio, ahora)
    try:
        with transaction.atomic():
            _bloquear_alumno(clase.escuela, clase.alumno)
            clase = _bloquear_clase(clase)
            if not puede_reprogramar(clase, membresia, usuario):
                raise PermissionError
            if clase.estado != Clase.Estado.POR_REPROGRAMAR:
                raise ReglaRota("Solo se reprograman las clases por reprogramar.")
            revisar_alumno(
                clase.alumno,
                clase.escuela,
                clase.tipo_vehiculo,
                inicio,
                excluir=clase.pk,
            )
            clase.instructor = elegir_instructor(clase.escuela, inicio, instructor)
            clase.vehiculo = elegir_vehiculo(clase.escuela, clase.tipo_vehiculo, inicio)
            clase.inicio = inicio
            clase.save(update_fields=["instructor", "vehiculo", "inicio"])
            local = timezone.localtime(inicio)
            _cambiar(
                clase,
                Clase.Estado.AGENDADA,
                usuario,
                f"Reprogramada al {local:%d/%m/%Y %H:%M}.",
            )
    except IntegrityError:
        raise ReglaRota("Ese horario se acaba de ocupar. Elige otro.")
    avisar(clase, "clase_agendada", [clase.alumno.email, clase.instructor.email])
    return clase


def vehiculo_a_mantenimiento(vehiculo, usuario, ahora=None):
    """Manda el vehículo a mantenimiento y deja sus clases futuras por reprogramar."""
    ahora = ahora or timezone.now()
    with transaction.atomic():
        vehiculo = Vehiculo.objects.select_for_update().get(pk=vehiculo.pk)
        vehiculo.en_mantenimiento = True
        vehiculo.save(update_fields=["en_mantenimiento"])
        afectadas = list(
            Clase.objects.select_for_update()
            .filter(vehiculo=vehiculo, estado=Clase.Estado.AGENDADA, inicio__gt=ahora)
            .select_related("alumno", "instructor", "vehiculo", "escuela")
        )
        for clase in afectadas:
            _cambiar(
                clase,
                Clase.Estado.POR_REPROGRAMAR,
                usuario,
                f"{vehiculo} entró a mantenimiento.",
            )
    for clase in afectadas:
        avisar(clase, "clase_por_reprogramar", [clase.alumno.email])
    return afectadas


def avisar(clase, plantilla, destinatarios):
    """Se llama después de guardar: si el correo falla, la clase ya quedó registrada."""
    enviar_aviso(
        plantilla,
        destinatarios,
        {
            "clase": clase,
            "escuela": clase.escuela,
            "url": settings.SITIO_URL.rstrip("/") + clase.get_absolute_url(),
        },
    )
