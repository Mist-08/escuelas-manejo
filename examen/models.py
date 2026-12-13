import uuid
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from escuelas.models import Escuela

# Reglas del examen teórico (módulo +2).
PREGUNTAS_POR_TEMA = 3
MINUTOS_POR_INTENTO = 20
TOLERANCIA = timedelta(seconds=10)  # lo que puede tardar en llegar la entrega
MAXIMO_INTENTOS = 3
HORAS_ENTRE_INTENTOS = 24
CALIFICACION_MINIMA = Decimal("80")


class Tema(models.Model):
    escuela = models.ForeignKey(Escuela, on_delete=models.CASCADE, related_name="temas")
    nombre = models.CharField(max_length=80)

    class Meta:
        ordering = ["nombre"]
        constraints = [
            models.UniqueConstraint(
                fields=["escuela", "nombre"], name="tema_unico_por_escuela"
            )
        ]

    def __str__(self):
        return self.nombre


class Pregunta(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    escuela = models.ForeignKey(
        Escuela, on_delete=models.CASCADE, related_name="preguntas"
    )
    tema = models.ForeignKey(Tema, on_delete=models.PROTECT, related_name="preguntas")
    texto = models.TextField()
    activa = models.BooleanField(default=True, db_index=True)
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["tema__nombre", "creada"]

    def __str__(self):
        return self.texto[:60]


class Opcion(models.Model):
    pregunta = models.ForeignKey(
        Pregunta, on_delete=models.CASCADE, related_name="opciones"
    )
    texto = models.CharField(max_length=200)
    correcta = models.BooleanField(default=False)

    class Meta:
        verbose_name = "opción"
        verbose_name_plural = "opciones"
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["pregunta"],
                condition=Q(correcta=True),
                name="una_opcion_correcta_por_pregunta",
            )
        ]

    def __str__(self):
        return self.texto


class Intento(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    escuela = models.ForeignKey(
        Escuela, on_delete=models.CASCADE, related_name="intentos"
    )
    alumno = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="intentos"
    )
    numero = models.PositiveSmallIntegerField("número")
    preguntas = models.ManyToManyField(
        Pregunta, through="Respuesta", related_name="intentos"
    )
    inicio = models.DateTimeField(default=timezone.now)
    limite = models.DateTimeField("límite")
    entregado = models.DateTimeField(null=True, blank=True)
    aciertos = models.PositiveSmallIntegerField(default=0)
    total = models.PositiveSmallIntegerField(default=0)
    calificacion = models.DecimalField(
        "calificación", max_digits=5, decimal_places=2, default=0
    )
    aprobado = models.BooleanField(default=False)

    class Meta:
        ordering = ["-inicio"]
        constraints = [
            # Máximo 3 intentos: el número va de 1 a 3 y no se repite.
            models.CheckConstraint(
                condition=Q(numero__gte=1, numero__lte=MAXIMO_INTENTOS),
                name="maximo_tres_intentos",
            ),
            models.UniqueConstraint(
                fields=["escuela", "alumno", "numero"], name="numero_de_intento_unico"
            ),
            models.UniqueConstraint(
                fields=["escuela", "alumno"],
                condition=Q(aprobado=True),
                name="un_solo_examen_aprobado",
            ),
        ]
        indexes = [
            models.Index(
                fields=["escuela", "alumno", "inicio"], name="intento_alumno_idx"
            )
        ]

    def __str__(self):
        return f"Intento {self.numero} de {self.alumno}"

    def save(self, *args, **kwargs):
        if not self.limite:
            self.limite = self.inicio + timedelta(minutes=MINUTOS_POR_INTENTO)
        super().save(*args, **kwargs)

    @property
    def en_curso(self):
        """Se calcula al consultarlo: si se pasó el tiempo, ya no está en curso."""
        return self.entregado is None and timezone.now() <= self.limite + TOLERANCIA

    @property
    def vencido_sin_entregar(self):
        return self.entregado is None and not self.en_curso

    @property
    def segundos_restantes(self):
        return max(0, int((self.limite - timezone.now()).total_seconds()))


class Respuesta(models.Model):
    intento = models.ForeignKey(
        Intento, on_delete=models.CASCADE, related_name="respuestas"
    )
    pregunta = models.ForeignKey(Pregunta, on_delete=models.PROTECT, related_name="+")
    orden = models.PositiveSmallIntegerField()
    opcion = models.ForeignKey(Opcion, on_delete=models.PROTECT, null=True, blank=True)

    class Meta:
        ordering = ["orden"]
        constraints = [
            models.UniqueConstraint(
                fields=["intento", "pregunta"], name="pregunta_una_vez_por_intento"
            )
        ]

    @property
    def correcta(self):
        return self.opcion is not None and self.opcion.correcta
