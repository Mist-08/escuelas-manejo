from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from clases.pagos import webhook_stripe
from cuentas.views import VistaPerfil

urlpatterns = [
    path(settings.ADMIN_URL, admin.site.urls),
    path("cuentas/perfil/", VistaPerfil.as_view(), name="perfil"),
    path("cuentas/", include("allauth.urls")),
    path("pagos/webhook/", webhook_stripe, name="webhook_stripe"),
    path("o/<slug:slug>/examen/", include("examen.urls")),
    path("o/<slug:slug>/", include("clases.urls")),
    path("", include("escuelas.urls")),
    path("", include("paginas.urls")),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

if "debug_toolbar" in settings.INSTALLED_APPS:
    from debug_toolbar.toolbar import debug_toolbar_urls

    urlpatterns += debug_toolbar_urls()
