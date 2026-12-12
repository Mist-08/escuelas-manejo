"""Validación de archivos subidos y miniaturas con Pillow."""

from io import BytesIO
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps

MAX_IMAGEN_MB = 2
MAX_DOCUMENTO_MB = 3
TAMANO_MINIATURA = (320, 320)


def validar_imagen(archivo):
    """Las imágenes pesan como máximo 2 MB."""
    if archivo.size > MAX_IMAGEN_MB * 1024 * 1024:
        raise ValidationError(f"La imagen pesa más de {MAX_IMAGEN_MB} MB.")


def validar_pdf(archivo):
    """Solo PDF de verdad (no basta con la extensión) y de máximo 3 MB."""
    if archivo.size > MAX_DOCUMENTO_MB * 1024 * 1024:
        raise ValidationError(f"El documento pesa más de {MAX_DOCUMENTO_MB} MB.")
    if Path(archivo.name).suffix.lower() != ".pdf":
        raise ValidationError("El documento debe ser un PDF.")
    posicion = archivo.tell()
    archivo.seek(0)
    encabezado = archivo.read(5)
    archivo.seek(posicion)
    if encabezado != b"%PDF-":
        raise ValidationError("El archivo no es un PDF válido.")


def crear_miniatura(imagen, tamano=TAMANO_MINIATURA):
    """Devuelve un JPEG reducido de la imagen, respetando la orientación de la foto."""
    imagen.open()
    with Image.open(imagen) as original:
        original = ImageOps.exif_transpose(original).convert("RGB")
        original.thumbnail(tamano)
        salida = BytesIO()
        original.save(salida, format="JPEG", quality=85)
    nombre = f"{Path(imagen.name).stem}-mini.jpg"
    return nombre, ContentFile(salida.getvalue())
