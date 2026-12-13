"""Reglas del examen teórico. Todo se decide en el servidor."""

import random
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from django.utils.formats import date_format

from escuelas.models import Membresia

from .models import (
    CALIFICACION_MINIMA,
    HORAS_ENTRE_INTENTOS,
    MAXIMO_INTENTOS,
    PREGUNTAS_POR_TEMA,
    TOLERANCIA,
    Intento,
    Opcion,
    Pregunta,
    Respuesta,
)


class ExamenNoDisponible(Exception):
    pass


def aprobo_examen(alumno, escuela):
    return Intento.objects.filter(
        escuela=escuela, alumno=alumno, aprobado=True
    ).exists()


def motivo_para_no_iniciar(intentos, ahora=None):
    """Por qué el alumno no puede empezar otro intento, o None si sí puede.

    `intentos` son los del alumno en esa escuela, ordenados por número.
    """
    ahora = ahora or timezone.now()
    if any(intento.aprobado for intento in intentos):
        return "Ya aprobaste el examen teórico."
    if len(intentos) >= MAXIMO_INTENTOS:
        return f"Ya usaste tus {MAXIMO_INTENTOS} intentos. Habla con la escuela."
    if intentos:
        siguiente = intentos[-1].inicio + timedelta(hours=HORAS_ENTRE_INTENTOS)
        if ahora < siguiente:
            cuando = date_format(
                timezone.localtime(siguiente), "j \\d\\e F \\a \\l\\a\\s H:i"
            )
            return f"Debes esperar {HORAS_ENTRE_INTENTOS} horas entre intentos: podrás hacerlo el {cuando}."
    return None


def elegir_preguntas(escuela, por_tema=PREGUNTAS_POR_TEMA):
    """Preguntas al azar de cada tema (solo activas y con su respuesta correcta)."""
    por_tema_ids = defaultdict(list)
    candidatas = Pregunta.objects.filter(
        escuela=escuela, activa=True, opciones__correcta=True
    ).values_list("id", "tema_id")
    for pregunta_id, tema_id in candidatas:
        por_tema_ids[tema_id].append(pregunta_id)
    elegidas = []
    for ids in por_tema_ids.values():
        elegidas += random.sample(ids, min(por_tema, len(ids)))
    random.shuffle(elegidas)
    return elegidas


def iniciar_intento(alumno, escuela, ahora=None):
    """Devuelve el intento en curso o crea uno nuevo si las reglas lo permiten."""
    ahora = ahora or timezone.now()
    with transaction.atomic():
        # Bloquea la membresía: dos clics a la vez no crean dos intentos.
        Membresia.objects.select_for_update().get(escuela=escuela, usuario=alumno)
        intentos = list(
            Intento.objects.filter(escuela=escuela, alumno=alumno).order_by("numero")
        )
        for intento in intentos:
            if intento.en_curso:
                return intento
        motivo = motivo_para_no_iniciar(intentos, ahora)
        if motivo:
            raise ExamenNoDisponible(motivo)
        preguntas = elegir_preguntas(escuela)
        if not preguntas:
            raise ExamenNoDisponible(
                "La escuela todavía no tiene preguntas para el examen."
            )
        intento = Intento.objects.create(
            escuela=escuela, alumno=alumno, numero=len(intentos) + 1, inicio=ahora
        )
        Respuesta.objects.bulk_create(
            Respuesta(intento=intento, pregunta_id=pregunta_id, orden=orden)
            for orden, pregunta_id in enumerate(preguntas, start=1)
        )
    return intento


def entregar_intento(intento_id, elegidas, ahora=None):
    """Califica un intento. `elegidas`: {id de pregunta (texto): id de opción (texto)}.

    Devuelve (intento, a_tiempo). Si llega después del límite, ninguna respuesta cuenta.
    Solo se aceptan opciones que pertenecen a cada pregunta del intento.
    """
    ahora = ahora or timezone.now()
    with transaction.atomic():
        intento = Intento.objects.select_for_update().get(pk=intento_id)
        if intento.entregado is not None:
            raise ExamenNoDisponible("Este intento ya se había entregado.")
        a_tiempo = ahora <= intento.limite + TOLERANCIA
        respuestas = list(intento.respuestas.all())
        opciones = Opcion.objects.in_bulk(
            [valor for valor in map(_entero, elegidas.values()) if valor is not None]
        )
        aciertos = 0
        for respuesta in respuestas:
            opcion = opciones.get(_entero(elegidas.get(str(respuesta.pregunta_id))))
            if a_tiempo and opcion and opcion.pregunta_id == respuesta.pregunta_id:
                respuesta.opcion = opcion
                aciertos += opcion.correcta
        Respuesta.objects.bulk_update(respuestas, ["opcion"])
        intento.entregado = ahora
        intento.total = len(respuestas)
        intento.aciertos = aciertos
        intento.calificacion = (
            Decimal(100 * aciertos / len(respuestas)).quantize(Decimal("0.01"))
            if respuestas
            else 0
        )
        intento.aprobado = a_tiempo and intento.calificacion >= CALIFICACION_MINIMA
        intento.save(
            update_fields=["entregado", "total", "aciertos", "calificacion", "aprobado"]
        )
    return intento, a_tiempo


def _entero(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None
