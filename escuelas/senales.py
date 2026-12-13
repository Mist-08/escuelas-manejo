from django.db.models.signals import post_delete, post_save

from .cache import invalidar_directorio

# Lo que se muestra en el directorio: escuelas, sus paquetes y su flota.
for modelo in ["escuelas.Escuela", "clases.Paquete", "clases.Vehiculo"]:
    post_save.connect(
        invalidar_directorio, sender=modelo, dispatch_uid=f"directorio-save-{modelo}"
    )
    post_delete.connect(
        invalidar_directorio, sender=modelo, dispatch_uid=f"directorio-delete-{modelo}"
    )
