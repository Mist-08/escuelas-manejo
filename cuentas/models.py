from django.contrib.auth.models import AbstractUser


class UsuarioPersonalizado(AbstractUser):
    def __str__(self):
        return self.nombre_visible

    @property
    def nombre_visible(self):
        """El nombre que ven los demás: nombre y apellidos o, si no los ha puesto, su
        nombre de usuario. Nunca el correo, para no exponerlo a otros miembros."""
        return self.get_full_name() or self.username
