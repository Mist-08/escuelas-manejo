"""URL de cada escuela: todas cuelgan de /o/<slug>/ (ver config/urls.py)."""

from django.urls import path

from . import views

urlpatterns = [
    path("paquetes/", views.VistaPaquetes.as_view(), name="paquetes"),
    path("paquetes/nuevo/", views.VistaNuevoPaquete.as_view(), name="nuevo_paquete"),
    path("paquetes/<uuid:pk>/editar/", views.VistaEditarPaquete.as_view(), name="editar_paquete"),
    path("vehiculos/", views.VistaVehiculos.as_view(), name="vehiculos"),
    path("vehiculos/nuevo/", views.VistaNuevoVehiculo.as_view(), name="nuevo_vehiculo"),
    path("vehiculos/<uuid:pk>/", views.VistaDetalleVehiculo.as_view(), name="detalle_vehiculo"),
    path("vehiculos/<uuid:pk>/editar/", views.VistaEditarVehiculo.as_view(), name="editar_vehiculo"),
    path(
        "vehiculos/<uuid:pk>/mantenimiento/",
        views.VistaMantenimiento.as_view(),
        name="mantenimiento_vehiculo",
    ),
]
