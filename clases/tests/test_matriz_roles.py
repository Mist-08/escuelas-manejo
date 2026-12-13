"""Cada vista de una escuela, probada con cada rol, con un miembro de otra escuela y con un anónimo.

Una sola tabla dice qué espera cada quien:
200 = puede verla, 403 = es miembro pero su rol no alcanza, 404 = no es miembro o el objeto no es suyo,
302 = anónimo, que va a iniciar sesión.
"""

from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from escuelas.fabricas import agregar_miembro, crear_escuela
from escuelas.models import Invitacion, Rol
from examen.models import Pregunta
from examen.reglas import iniciar_intento

from ..models import Clase, Compra, TipoVehiculo
from .test_agenda import a_las, comprar
from .test_paquetes_vehiculos import crear_paquete, crear_vehiculo

QUIENES = [
    "direccion",
    "recepcion",
    "instructor",
    "alumno",
    "otro_alumno",
    "ajeno",
    "anonimo",
]


def esperado(permitidos, propio_de_alumno=False):
    """Respuesta esperada de cada quien, dados los roles que sí pueden entrar."""
    tabla = {}
    for quien in QUIENES:
        if quien == "anonimo":
            tabla[quien] = 302
        elif quien == "ajeno":
            tabla[quien] = 404
        else:
            rol = "alumno" if quien == "otro_alumno" else quien
            if rol not in permitidos:
                tabla[quien] = 403
            elif quien == "otro_alumno" and propio_de_alumno:
                tabla[quien] = 404  # su rol puede, pero el objeto es de otro alumno
            else:
                tabla[quien] = 200
    return tabla


TODOS = ["direccion", "recepcion", "instructor", "alumno"]
PERSONAL = ["direccion", "recepcion", "instructor"]


class PruebasMatrizDeRoles(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.escuela = crear_escuela("Autoescuela Centro")
        cls.usuarios = {
            "direccion": cls.escuela.dueno,
            "recepcion": agregar_miembro(cls.escuela, "recepcion", Rol.RECEPCION),
            "instructor": agregar_miembro(cls.escuela, "instructor", Rol.INSTRUCTOR),
            "alumno": agregar_miembro(cls.escuela, "alumno", Rol.ALUMNO),
            "otro_alumno": agregar_miembro(cls.escuela, "otro", Rol.ALUMNO),
        }
        otra = crear_escuela("Autoescuela Norte")
        cls.usuarios["ajeno"] = agregar_miembro(otra, "ajeno", Rol.DIRECCION)

        alumno = cls.usuarios["alumno"]
        cls.paquete = crear_paquete(cls.escuela, "Intensivo")
        cls.vehiculo = crear_vehiculo(cls.escuela, "MAT-001", TipoVehiculo.ESTANDAR)
        cls.compra = comprar(alumno, cls.escuela, estado=Compra.Estado.PAGADA)
        cls.clase = Clase.objects.create(
            escuela=cls.escuela,
            alumno=alumno,
            instructor=cls.usuarios["instructor"],
            vehiculo=cls.vehiculo,
            tipo_vehiculo=TipoVehiculo.ESTANDAR,
            inicio=a_las(3, 10),
        )
        call_command("cargar_banco_preguntas", cls.escuela.slug, stdout=StringIO())
        cls.pregunta = Pregunta.objects.filter(escuela=cls.escuela).first()
        cls.intento = iniciar_intento(alumno, cls.escuela)
        cls.invitacion = Invitacion.objects.create(
            escuela=cls.escuela,
            correo="nuevo@ejemplo.mx",
            rol=Rol.ALUMNO,
            invitada_por=cls.escuela.dueno,
        )

    def url(self, nombre, *args):
        return reverse(nombre, args=[self.escuela.slug, *args])

    def revisar(self, metodo, url, tabla):
        for quien, codigo in tabla.items():
            with self.subTest(url=url, quien=quien):
                self.client.logout()
                if quien != "anonimo":
                    self.client.force_login(self.usuarios[quien])
                respuesta = getattr(self.client, metodo)(url)
                self.assertEqual(respuesta.status_code, codigo)
                if codigo == 302:
                    self.assertIn(reverse("account_login"), respuesta["Location"])

    def test_paginas(self):
        paginas = [
            ("panel_escuela", [], esperado(TODOS)),
            ("miembros", [], esperado(["direccion", "recepcion"])),
            (
                "cancelar_invitacion",
                [self.invitacion.pk],
                esperado(["direccion", "recepcion"]),
            ),
            ("paquetes", [], esperado(TODOS)),
            ("nuevo_paquete", [], esperado(["direccion"])),
            ("editar_paquete", [self.paquete.pk], esperado(["direccion"])),
            ("vehiculos", [], esperado(PERSONAL)),
            ("nuevo_vehiculo", [], esperado(["direccion"])),
            ("detalle_vehiculo", [self.vehiculo.pk], esperado(PERSONAL)),
            ("editar_vehiculo", [self.vehiculo.pk], esperado(["direccion"])),
            ("clases", [], esperado(TODOS)),
            ("agendar", [], esperado(["alumno", "recepcion"])),
            ("detalle_clase", [self.clase.pk], esperado(TODOS, propio_de_alumno=True)),
            ("instructores", [], esperado(["direccion", "recepcion"])),
            ("alumnos", [], esperado(PERSONAL)),
            ("compras", [], esperado(["direccion", "recepcion", "alumno"])),
            (
                "detalle_compra",
                [self.compra.pk],
                esperado(["direccion", "recepcion", "alumno"], propio_de_alumno=True),
            ),
            ("indicadores", [], esperado(["direccion"])),
            ("examen", [], esperado(TODOS)),
            ("intento", [self.intento.pk], esperado(["alumno"], propio_de_alumno=True)),
            ("preguntas", [], esperado(["direccion", "instructor"])),
            ("nueva_pregunta", [], esperado(["direccion", "instructor"])),
            (
                "editar_pregunta",
                [self.pregunta.pk],
                esperado(["direccion", "instructor"]),
            ),
        ]
        for nombre, args, tabla in paginas:
            self.revisar("get", self.url(nombre, *args), tabla)

    def test_acciones_sin_permiso(self):
        """Las acciones (POST) se rechazan a quien no le corresponden aunque escriba la URL a mano."""
        acciones = [
            ("invitar", [], ["direccion", "recepcion"]),
            ("comprar_paquete", [self.paquete.pk], ["alumno"]),
            ("iniciar_intento", [], ["alumno"]),
            ("nuevo_tema", [], ["direccion", "instructor"]),
        ]
        for nombre, args, permitidos in acciones:
            tabla = {q: c for q, c in esperado(permitidos).items() if c != 200}
            self.revisar("post", self.url(nombre, *args), tabla)

    def test_acciones_sobre_una_clase(self):
        """Cancelar y marcar tomada: un alumno no toca clases ajenas ni marca tomadas."""
        cancelar = self.url("cancelar_clase", self.clase.pk)
        tomada = self.url("clase_tomada", self.clase.pk)
        self.revisar(
            "post", cancelar, {"otro_alumno": 404, "ajeno": 404, "anonimo": 302}
        )
        self.revisar(
            "post",
            tomada,
            {
                "alumno": 403,
                "recepcion": 403,
                "otro_alumno": 404,
                "ajeno": 404,
                "anonimo": 302,
            },
        )
        self.clase.refresh_from_db()
        self.assertEqual(self.clase.estado, Clase.Estado.AGENDADA)
