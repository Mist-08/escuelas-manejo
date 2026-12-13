"""URL del examen de cada escuela: cuelgan de /o/<slug>/examen/ (ver config/urls.py)."""

from django.urls import path

from . import views

urlpatterns = [
    path("", views.VistaExamen.as_view(), name="examen"),
    path("iniciar/", views.VistaIniciarIntento.as_view(), name="iniciar_intento"),
    path("intentos/<uuid:pk>/", views.VistaIntento.as_view(), name="intento"),
    path("preguntas/", views.VistaPreguntas.as_view(), name="preguntas"),
    path("preguntas/nueva/", views.VistaNuevaPregunta.as_view(), name="nueva_pregunta"),
    path(
        "preguntas/<uuid:pk>/editar/",
        views.VistaEditarPregunta.as_view(),
        name="editar_pregunta",
    ),
    path("temas/nuevo/", views.VistaNuevoTema.as_view(), name="nuevo_tema"),
]
