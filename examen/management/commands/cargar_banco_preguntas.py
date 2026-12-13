from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from escuelas.models import Escuela
from examen.models import Opcion, Pregunta, Tema

# (tema, pregunta, [opciones], índice de la correcta)
BANCO = [
    (
        "Señales de tránsito",
        "¿Qué indica un semáforo en ámbar?",
        [
            "Acelerar para ganar el paso",
            "Prepararse para detenerse",
            "Que el paso es libre",
            "Detenerse solo si hay peatones",
        ],
        1,
    ),
    (
        "Señales de tránsito",
        "Una señal octagonal roja con la palabra ALTO significa:",
        [
            "Disminuir la velocidad",
            "Ceder el paso",
            "Detenerse por completo",
            "Prohibido estacionarse",
        ],
        2,
    ),
    (
        "Señales de tránsito",
        "Las señales preventivas suelen ser:",
        [
            "Rectángulos azules",
            "Rombos amarillos",
            "Círculos rojos",
            "Rectángulos verdes",
        ],
        1,
    ),
    (
        "Señales de tránsito",
        "Una línea continua en el centro del camino indica:",
        [
            "Se puede rebasar con precaución",
            "Está prohibido rebasar",
            "Carril exclusivo de transporte",
            "Fin de la zona escolar",
        ],
        1,
    ),
    (
        "Señales de tránsito",
        "Un agente de tránsito con el brazo extendido hacia el frente indica a quien viene de frente:",
        ["Avanzar", "Detenerse", "Dar vuelta a la derecha", "Acelerar"],
        1,
    ),
    (
        "Reglamento",
        "¿Quién tiene preferencia en un cruce de peatones sin semáforo?",
        [
            "El vehículo más grande",
            "El peatón",
            "El que llegó primero",
            "El que va más rápido",
        ],
        1,
    ),
    (
        "Reglamento",
        "El uso del cinturón de seguridad es obligatorio para:",
        [
            "Solo el conductor",
            "Conductor y copiloto",
            "Todos los ocupantes",
            "Solo en carretera",
        ],
        2,
    ),
    (
        "Reglamento",
        "Usar el celular en la mano mientras manejas está:",
        [
            "Permitido en semáforos",
            "Prohibido",
            "Permitido a baja velocidad",
            "Permitido con manos libres apagado",
        ],
        1,
    ),
    (
        "Reglamento",
        "Para dar vuelta a la izquierda debes colocarte en:",
        [
            "El carril derecho",
            "El carril central",
            "El carril izquierdo",
            "Cualquier carril",
        ],
        2,
    ),
    (
        "Reglamento",
        "Los niños menores de 12 años deben viajar:",
        [
            "En el asiento delantero",
            "En el asiento trasero",
            "En las piernas de un adulto",
            "Donde quieran",
        ],
        1,
    ),
    (
        "Manejo defensivo",
        "La distancia segura con el vehículo de adelante en ciudad es de al menos:",
        ["1 segundo", "3 segundos", "Medio segundo", "No importa"],
        1,
    ),
    (
        "Manejo defensivo",
        "Si el piso está mojado debes:",
        [
            "Frenar de golpe",
            "Aumentar la distancia y reducir la velocidad",
            "Manejar igual",
            "Usar luces altas",
        ],
        1,
    ),
    (
        "Manejo defensivo",
        "Los puntos ciegos se revisan:",
        [
            "Solo con el espejo central",
            "Girando la cabeza antes de cambiar de carril",
            "No es necesario revisarlos",
            "Con las luces intermitentes",
        ],
        1,
    ),
    (
        "Manejo defensivo",
        "Al sentir sueño al volante lo correcto es:",
        [
            "Subir el volumen",
            "Abrir la ventana y seguir",
            "Detenerse en un lugar seguro y descansar",
            "Acelerar para llegar antes",
        ],
        2,
    ),
    (
        "Primeros auxilios",
        "Ante un choque con heridos, lo primero es:",
        [
            "Mover a los heridos",
            "Asegurar la zona y pedir ayuda al 911",
            "Dar agua a los heridos",
            "Retirarse del lugar",
        ],
        1,
    ),
    (
        "Primeros auxilios",
        "Si una persona herida está consciente y en un lugar seguro:",
        [
            "Se le levanta de inmediato",
            "No se le mueve y se espera a la ayuda",
            "Se le da de comer",
            "Se le quita el casco con fuerza",
        ],
        1,
    ),
    (
        "Primeros auxilios",
        "El número de emergencias en México es:",
        ["066", "911", "060", "089"],
        1,
    ),
    (
        "Primeros auxilios",
        "En una hemorragia se debe:",
        [
            "Lavar con alcohol",
            "Presionar la herida con una tela limpia",
            "Dejarla sangrar",
            "Poner hielo directamente",
        ],
        1,
    ),
]


class Command(BaseCommand):
    help = "Carga un banco de preguntas de ejemplo en una escuela (no duplica las que ya están)."

    def add_arguments(self, parser):
        parser.add_argument(
            "slug", help="slug de la escuela, como aparece en /o/<slug>/"
        )

    @transaction.atomic
    def handle(self, *args, slug, **options):
        try:
            escuela = Escuela.objects.get(slug=slug)
        except Escuela.DoesNotExist:
            raise CommandError(f"No existe la escuela {slug}.")
        nuevas = 0
        for nombre_tema, texto, opciones, correcta in BANCO:
            tema, _ = Tema.objects.get_or_create(escuela=escuela, nombre=nombre_tema)
            if Pregunta.objects.filter(escuela=escuela, texto=texto).exists():
                continue
            pregunta = Pregunta.objects.create(escuela=escuela, tema=tema, texto=texto)
            Opcion.objects.bulk_create(
                Opcion(pregunta=pregunta, texto=opcion, correcta=numero == correcta)
                for numero, opcion in enumerate(opciones)
            )
            nuevas += 1
        self.stdout.write(self.style.SUCCESS(f"{escuela}: {nuevas} preguntas nuevas."))
