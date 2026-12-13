"""Datos de ejemplo de una escuela: paquetes, vehículos con foto y tarjeta, y banco de preguntas.

    python manage.py cargar_demo autoescuela-centro

Se puede repetir: no duplica nada. Las fotos son de Wikimedia Commons (créditos en el README)
y las tarjetas de circulación dicen "documento de ejemplo".
"""

from decimal import Decimal
from pathlib import Path

from django.core.files import File
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from clases.models import Paquete, TipoVehiculo, Vehiculo
from escuelas.models import Escuela

DATOS = Path(__file__).resolve().parents[2] / "datos" / "vehiculos"

VEHICULOS = [
    ("TRC-1024", "Nissan", "Versa", 2024, TipoVehiculo.ESTANDAR),
    ("TRC-2048", "Chevrolet", "Aveo", 2023, TipoVehiculo.ESTANDAR),
    ("TRC-4096", "Volkswagen", "Vento", 2022, TipoVehiculo.ESTANDAR),
    ("TRA-3110", "Kia", "Rio", 2025, TipoVehiculo.AUTOMATICO),
    ("TRA-5150", "Toyota", "Yaris", 2024, TipoVehiculo.AUTOMATICO),
]

PAQUETES = [
    (
        "Teórico",
        Paquete.Tipo.TEORICO,
        8,
        0,
        "1200.00",
        "Reglamento, señales y manejo defensivo en aula.",
    ),
    (
        "Práctico 10 clases",
        Paquete.Tipo.PRACTICO,
        0,
        10,
        "3500.00",
        "Diez clases de una hora con instructor.",
    ),
    (
        "Completo",
        Paquete.Tipo.MIXTO,
        8,
        15,
        "5900.00",
        "Teoría más quince prácticas: lo más pedido.",
    ),
]


class Command(BaseCommand):
    help = "Carga paquetes, vehículos con foto y el banco de preguntas de ejemplo en una escuela."

    def add_arguments(self, parser):
        parser.add_argument("slug")

    @transaction.atomic
    def handle(self, *args, slug, **options):
        try:
            escuela = Escuela.objects.get(slug=slug)
        except Escuela.DoesNotExist:
            raise CommandError(f"No existe la escuela {slug}.")

        for nombre, tipo, teoricas, practicas, precio, descripcion in PAQUETES:
            _, nuevo = Paquete.objects.get_or_create(
                escuela=escuela,
                nombre=nombre,
                defaults=dict(
                    tipo=tipo,
                    clases_teoricas=teoricas,
                    clases_practicas=practicas,
                    precio=Decimal(precio),
                    descripcion=descripcion,
                ),
            )
            self.stdout.write(f"Paquete {nombre}: {'nuevo' if nuevo else 'ya existía'}")

        for placas, marca, modelo, anio, tipo in VEHICULOS:
            if Vehiculo.objects.filter(placas=placas).exists():
                self.stdout.write(f"Vehículo {placas}: ya existía")
                continue
            vehiculo = Vehiculo(
                escuela=escuela,
                placas=placas,
                marca=marca,
                modelo=modelo,
                anio=anio,
                tipo=tipo,
            )
            with (DATOS / f"{placas}.jpg").open("rb") as foto, (
                DATOS / f"{placas}.pdf"
            ).open("rb") as tarjeta:
                vehiculo.foto.save(f"{placas.lower()}.jpg", File(foto), save=False)
                vehiculo.tarjeta_circulacion.save(
                    f"tarjeta-{placas.lower()}.pdf", File(tarjeta), save=False
                )
                vehiculo.save()
            self.stdout.write(f"Vehículo {vehiculo}: nuevo")

        call_command("cargar_banco_preguntas", slug, stdout=self.stdout)
        self.stdout.write(self.style.SUCCESS(f"Datos de ejemplo listos en {escuela}."))
