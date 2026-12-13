"""URL de cada escuela: todas cuelgan de /o/<slug>/ (ver config/urls.py)."""

from django.urls import path

from . import pagos, panel, views

urlpatterns = [
    path("paquetes/", views.VistaPaquetes.as_view(), name="paquetes"),
    path("paquetes/nuevo/", views.VistaNuevoPaquete.as_view(), name="nuevo_paquete"),
    path(
        "paquetes/<uuid:pk>/editar/",
        views.VistaEditarPaquete.as_view(),
        name="editar_paquete",
    ),
    path("vehiculos/", views.VistaVehiculos.as_view(), name="vehiculos"),
    path("vehiculos/nuevo/", views.VistaNuevoVehiculo.as_view(), name="nuevo_vehiculo"),
    path(
        "vehiculos/<uuid:pk>/",
        views.VistaDetalleVehiculo.as_view(),
        name="detalle_vehiculo",
    ),
    path(
        "vehiculos/<uuid:pk>/editar/",
        views.VistaEditarVehiculo.as_view(),
        name="editar_vehiculo",
    ),
    path(
        "vehiculos/<uuid:pk>/mantenimiento/",
        views.VistaMantenimiento.as_view(),
        name="mantenimiento_vehiculo",
    ),
]

urlpatterns += [
    path("clases/", views.VistaClases.as_view(), name="clases"),
    path("clases/agendar/", views.VistaAgendar.as_view(), name="agendar"),
    path("clases/<uuid:pk>/", views.VistaDetalleClase.as_view(), name="detalle_clase"),
    path(
        "clases/<uuid:pk>/cancelar/",
        views.VistaCancelarClase.as_view(),
        name="cancelar_clase",
    ),
    path(
        "clases/<uuid:pk>/tomada/",
        views.VistaClaseTomada.as_view(),
        name="clase_tomada",
    ),
    path(
        "clases/<uuid:pk>/reprogramar/",
        views.VistaReprogramar.as_view(),
        name="reprogramar_clase",
    ),
    path("instructores/", views.VistaInstructores.as_view(), name="instructores"),
    path("alumnos/", views.VistaAlumnos.as_view(), name="alumnos"),
]

urlpatterns += [
    path(
        "paquetes/<uuid:pk>/comprar/",
        pagos.VistaComprarPaquete.as_view(),
        name="comprar_paquete",
    ),
    path("compras/", pagos.VistaCompras.as_view(), name="compras"),
    path(
        "compras/<uuid:pk>/", pagos.VistaDetalleCompra.as_view(), name="detalle_compra"
    ),
]

urlpatterns += [
    path("indicadores/", panel.VistaIndicadores.as_view(), name="indicadores"),
]
