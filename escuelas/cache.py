"""Caché del directorio público (la página pública más visitada).

En lugar de borrar cada combinación de filtros, se guarda un número de versión que
forma parte de la llave del fragmento en caché. Cuando cambia una escuela, un paquete
o un vehículo, la versión sube y todas las copias anteriores dejan de usarse.
"""

from django.core.cache import cache

LLAVE_VERSION = "directorio:version"


def version_directorio():
    return cache.get_or_set(LLAVE_VERSION, 1, timeout=None)


def invalidar_directorio(**kwargs):
    try:
        cache.incr(LLAVE_VERSION)
    except ValueError:
        cache.set(LLAVE_VERSION, 2, timeout=None)
