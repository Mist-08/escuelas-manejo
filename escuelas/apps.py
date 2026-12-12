from django.apps import AppConfig


class EscuelasConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "escuelas"

    def ready(self):
        from . import senales  # noqa: F401
