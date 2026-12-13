from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand

GRUPOS = {
    "Plataforma": ["escuelas.aprobar_escuela", "escuelas.view_escuela"],
}


class Command(BaseCommand):
    help = "Crea los grupos de la plataforma con sus permisos (se puede repetir)."

    def handle(self, *args, **options):
        for nombre, permisos in GRUPOS.items():
            grupo, _ = Group.objects.get_or_create(name=nombre)
            for permiso in permisos:
                app, codename = permiso.split(".")
                grupo.permissions.add(
                    Permission.objects.get(
                        content_type__app_label=app, codename=codename
                    )
                )
            self.stdout.write(
                self.style.SUCCESS(f"Grupo {nombre}: {len(permisos)} permisos.")
            )
