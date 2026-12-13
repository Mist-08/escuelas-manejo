"""Aislamiento entre escuelas, resuelto en un solo lugar.

Toda vista que vive bajo /o/<slug>/ hereda de MiembroEscuelaMixin:

- Sin sesión: va a iniciar sesión.
- La escuela no existe, no está aprobada o el usuario no es miembro: 404.
- Es miembro, pero su rol no está en `roles`: 403.
- Las listas y detalles solo ven objetos de esa escuela (get_queryset).
"""

from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404

from .models import Escuela, Membresia


class MiembroEscuelaMixin(LoginRequiredMixin):
    roles = None  # None: cualquier miembro; si no, una lista de Rol

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        self.escuela = get_object_or_404(
            Escuela, slug=kwargs["slug"], estado=Escuela.Estado.APROBADA
        )
        try:
            self.membresia = Membresia.objects.get(
                escuela=self.escuela, usuario=request.user
            )
        except Membresia.DoesNotExist:
            raise Http404("No eres miembro de esta escuela.")
        if self.roles is not None and self.membresia.rol not in self.roles:
            raise PermissionDenied("Tu rol en esta escuela no permite esta acción.")
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        return super().get_queryset().filter(escuela=self.escuela)

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["escuela"] = self.escuela
        contexto["membresia"] = self.membresia
        return contexto
