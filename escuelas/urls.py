from django.urls import path

from . import views

urlpatterns = [
    path("escuelas/", views.VistaMisEscuelas.as_view(), name="mis_escuelas"),
    path("escuelas/nueva/", views.VistaRegistrarEscuela.as_view(), name="registrar_escuela"),
    path("escuelas/pendientes/", views.VistaEscuelasPendientes.as_view(), name="escuelas_pendientes"),
    path("escuelas/<int:pk>/decidir/", views.VistaDecidirEscuela.as_view(), name="decidir_escuela"),
    path("invitaciones/<uuid:pk>/", views.VistaAceptarInvitacion.as_view(), name="aceptar_invitacion"),
    path("o/<slug:slug>/", views.VistaPanelEscuela.as_view(), name="panel_escuela"),
    path("o/<slug:slug>/miembros/", views.VistaMiembros.as_view(), name="miembros"),
    path("o/<slug:slug>/miembros/invitar/", views.VistaInvitar.as_view(), name="invitar"),
]
