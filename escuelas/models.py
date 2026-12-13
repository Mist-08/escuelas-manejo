import uuid
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models.functions import Lower
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

from .archivos import crear_miniatura, validar_imagen

DIAS_VIGENCIA_INVITACION = 7


class Rol(models.TextChoices):
    ALUMNO = "alumno", "Alumno"
    INSTRUCTOR = "instructor", "Instructor"
    RECEPCION = "recepcion", "Recepción"
    DIRECCION = "direccion", "Dirección"


class Escuela(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente de aprobación"
        APROBADA = "aprobada", "Aprobada"
        RECHAZADA = "rechazada", "Rechazada"

    nombre = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True, editable=False)
    descripcion = models.TextField("descripción", blank=True)
    direccion = models.CharField("dirección", max_length=200)
    telefono = models.CharField("teléfono", max_length=20)
    logo = models.ImageField(
        upload_to="escuelas/logos/", blank=True, validators=[validar_imagen]
    )
    miniatura = models.ImageField(
        upload_to="escuelas/miniaturas/", blank=True, editable=False
    )
    dueno = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="escuelas_propias",
        verbose_name="dueño",
    )
    miembros = models.ManyToManyField(
        settings.AUTH_USER_MODEL, through="Membresia", related_name="escuelas"
    )
    estado = models.CharField(
        max_length=10, choices=Estado.choices, default=Estado.PENDIENTE, db_index=True
    )
    motivo_rechazo = models.CharField(max_length=200, blank=True)
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nombre"]
        permissions = [("aprobar_escuela", "Puede aprobar o rechazar escuelas")]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._logo_original = self.logo.name

    def __str__(self):
        return self.nombre

    def get_absolute_url(self):
        return reverse("panel_escuela", kwargs={"slug": self.slug})

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = self._slug_libre()
        if self.logo.name != self._logo_original:
            if self.logo:
                self.miniatura.save(*crear_miniatura(self.logo), save=False)
            else:
                self.miniatura = ""
        super().save(*args, **kwargs)
        self._logo_original = self.logo.name

    def _slug_libre(self):
        base = slugify(self.nombre)[:120] or "escuela"
        slug, numero = base, 2
        while Escuela.objects.filter(slug=slug).exists():
            slug, numero = f"{base}-{numero}", numero + 1
        return slug


class Membresia(models.Model):
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="membresias"
    )
    escuela = models.ForeignKey(
        Escuela, on_delete=models.CASCADE, related_name="membresias"
    )
    rol = models.CharField(max_length=10, choices=Rol.choices)
    desde = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "membresía"
        ordering = ["escuela", "rol"]
        constraints = [
            models.UniqueConstraint(
                fields=["usuario", "escuela"], name="una_membresia_por_escuela"
            )
        ]

    def __str__(self):
        return f"{self.usuario} · {self.get_rol_display()} en {self.escuela}"


class Invitacion(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    escuela = models.ForeignKey(
        Escuela, on_delete=models.CASCADE, related_name="invitaciones"
    )
    correo = models.EmailField()
    rol = models.CharField(max_length=10, choices=Rol.choices)
    invitada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+"
    )
    creada = models.DateTimeField(auto_now_add=True)
    aceptada = models.DateTimeField(null=True, blank=True)
    aceptada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta:
        verbose_name = "invitación"
        verbose_name_plural = "invitaciones"
        ordering = ["-creada"]
        constraints = [
            models.UniqueConstraint(
                "escuela",
                Lower("correo"),
                condition=models.Q(aceptada__isnull=True),
                name="una_invitacion_pendiente_por_correo",
                violation_error_message="Ya hay una invitación pendiente para ese correo.",
            )
        ]

    def __str__(self):
        return f"{self.correo} → {self.escuela} ({self.get_rol_display()})"

    def get_absolute_url(self):
        return reverse("aceptar_invitacion", kwargs={"pk": self.pk})

    @property
    def vence(self):
        return self.creada + timedelta(days=DIAS_VIGENCIA_INVITACION)

    @property
    def vencida(self):
        """Se calcula al consultarla: nada la marca como vencida por sí solo."""
        return timezone.now() >= self.vence

    @property
    def usada(self):
        return self.aceptada is not None
