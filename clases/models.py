import uuid
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Upper
from django.urls import reverse

from escuelas.archivos import crear_miniatura, validar_imagen, validar_pdf
from escuelas.models import Escuela

# Stripe no cobra menos de $10.00 MXN.
PRECIO_MINIMO = Decimal("10.00")


class TipoVehiculo(models.TextChoices):
    ESTANDAR = "estandar", "Estándar"
    AUTOMATICO = "automatico", "Automático"


class Paquete(models.Model):
    class Tipo(models.TextChoices):
        TEORICO = "teorico", "Teórico"
        PRACTICO = "practico", "Práctico"
        MIXTO = "mixto", "Mixto"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    escuela = models.ForeignKey(Escuela, on_delete=models.CASCADE, related_name="paquetes")
    nombre = models.CharField(max_length=80)
    descripcion = models.TextField("descripción", blank=True)
    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    clases_teoricas = models.PositiveSmallIntegerField("clases teóricas", default=0)
    clases_practicas = models.PositiveSmallIntegerField("clases prácticas", default=0)
    precio = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(PRECIO_MINIMO, "El precio mínimo es de $10.00.")],
    )
    activo = models.BooleanField(default=True, help_text="Solo los activos se pueden comprar.")
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["precio"]
        constraints = [
            models.UniqueConstraint(
                fields=["escuela", "nombre"],
                name="paquete_nombre_unico_por_escuela",
                violation_error_message="Ya tienes un paquete con ese nombre.",
            ),
            models.CheckConstraint(
                condition=Q(precio__gte=PRECIO_MINIMO), name="paquete_precio_minimo"
            ),
            models.CheckConstraint(
                condition=(
                    Q(tipo="teorico", clases_teoricas__gt=0, clases_practicas=0)
                    | Q(tipo="practico", clases_teoricas=0, clases_practicas__gt=0)
                    | Q(tipo="mixto", clases_teoricas__gt=0, clases_practicas__gt=0)
                ),
                name="paquete_clases_segun_tipo",
                violation_error_message=(
                    "Un paquete teórico solo tiene clases teóricas, uno práctico solo "
                    "prácticas y uno mixto tiene de las dos."
                ),
            ),
        ]
        indexes = [models.Index(fields=["escuela", "activo"], name="paquete_escuela_activo_idx")]

    def __str__(self):
        return f"{self.nombre} ({self.escuela})"

    def get_absolute_url(self):
        return reverse("editar_paquete", kwargs={"slug": self.escuela.slug, "pk": self.pk})


class Vehiculo(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    escuela = models.ForeignKey(Escuela, on_delete=models.CASCADE, related_name="vehiculos")
    placas = models.CharField(max_length=10)
    marca = models.CharField(max_length=40)
    modelo = models.CharField(max_length=40)
    anio = models.PositiveSmallIntegerField("año")
    tipo = models.CharField(
        "transmisión", max_length=10, choices=TipoVehiculo.choices, db_index=True
    )
    foto = models.ImageField(upload_to="vehiculos/fotos/", blank=True, validators=[validar_imagen])
    miniatura = models.ImageField(upload_to="vehiculos/miniaturas/", blank=True, editable=False)
    tarjeta_circulacion = models.FileField(
        "tarjeta de circulación (PDF)",
        upload_to="vehiculos/tarjetas/",
        blank=True,
        validators=[validar_pdf],
    )
    en_mantenimiento = models.BooleanField(default=False, db_index=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "vehículo"
        ordering = ["marca", "modelo", "placas"]
        constraints = [
            models.UniqueConstraint(
                Upper("placas"),
                name="placas_unicas",
                violation_error_message="Ya hay un vehículo registrado con esas placas.",
            )
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._foto_original = self.foto.name

    def __str__(self):
        return f"{self.marca} {self.modelo} · {self.placas}"

    def get_absolute_url(self):
        return reverse("detalle_vehiculo", kwargs={"slug": self.escuela.slug, "pk": self.pk})

    def save(self, *args, **kwargs):
        self.placas = self.placas.strip().upper()
        if self.foto.name != self._foto_original:
            if self.foto:
                self.miniatura.save(*crear_miniatura(self.foto), save=False)
            else:
                self.miniatura = ""
        super().save(*args, **kwargs)
        self._foto_original = self.foto.name
