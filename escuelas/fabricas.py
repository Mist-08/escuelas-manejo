"""Datos para las pruebas: usuarios, escuelas y membresías."""

from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from .models import Escuela, Membresia, Rol

CLAVE = "Clave-segura-2026"


def crear_usuario(nombre):
    return get_user_model().objects.create_user(
        username=nombre,
        email=f"{nombre}@ejemplo.mx",
        password=CLAVE,
        first_name=nombre.capitalize(),
        last_name="Prueba",
    )


def crear_escuela(nombre="Autoescuela Centro", dueno=None, aprobada=True):
    dueno = dueno or crear_usuario(f"dueno-{Escuela.objects.count() + 1}")
    escuela = Escuela.objects.create(
        nombre=nombre,
        direccion="Av. Juárez 100",
        telefono="8711234567",
        dueno=dueno,
        estado=Escuela.Estado.APROBADA if aprobada else Escuela.Estado.PENDIENTE,
    )
    Membresia.objects.create(usuario=dueno, escuela=escuela, rol=Rol.DIRECCION)
    return escuela


def agregar_miembro(escuela, nombre, rol):
    usuario = crear_usuario(nombre)
    Membresia.objects.create(usuario=usuario, escuela=escuela, rol=rol)
    return usuario


def imagen_de_prueba(nombre="logo.png", ancho=800, alto=600):
    salida = BytesIO()
    Image.new("RGB", (ancho, alto), "#24467b").save(salida, format="PNG")
    return SimpleUploadedFile(nombre, salida.getvalue(), content_type="image/png")
