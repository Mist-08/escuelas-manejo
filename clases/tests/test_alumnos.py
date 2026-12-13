"""Avance de los alumnos: lo que dirección, recepción e instructores ven de cada alumno."""

from django.test import TestCase
from django.urls import reverse

from escuelas.fabricas import agregar_miembro, crear_escuela
from escuelas.models import Rol

from ..models import Clase, Compra, TipoVehiculo
from .test_agenda import a_las, aprobar_examen, comprar
from .test_paquetes_vehiculos import crear_vehiculo


class PruebasAvanceDeAlumnos(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.escuela = crear_escuela("Autoescuela Centro")
        cls.recepcion = agregar_miembro(cls.escuela, "recepcion", Rol.RECEPCION)
        cls.instructor = agregar_miembro(cls.escuela, "instructor", Rol.INSTRUCTOR)
        cls.ana = agregar_miembro(cls.escuela, "ana", Rol.ALUMNO)
        cls.beto = agregar_miembro(cls.escuela, "beto", Rol.ALUMNO)
        cls.beto.first_name = "Begoña"
        cls.beto.save()
        vehiculo = crear_vehiculo(cls.escuela, "AVA-001", TipoVehiculo.ESTANDAR)

        aprobar_examen(cls.ana, cls.escuela)
        comprar(cls.ana, cls.escuela, practicas=10)
        comprar(
            cls.ana, cls.escuela, practicas=5, estado=Compra.Estado.PENDIENTE
        )  # no cuenta
        estados = [
            Clase.Estado.TOMADA,
            Clase.Estado.TOMADA,
            Clase.Estado.CANCELADA_TARDE,
            Clase.Estado.CANCELADA,
        ]
        for dia, estado in enumerate(estados, start=1):
            Clase.objects.create(
                escuela=cls.escuela,
                alumno=cls.ana,
                instructor=cls.instructor,
                vehiculo=vehiculo,
                tipo_vehiculo=TipoVehiculo.ESTANDAR,
                inicio=a_las(-dia, 10),
                estado=estado,
            )
        cls.proxima = Clase.objects.create(
            escuela=cls.escuela,
            alumno=cls.ana,
            instructor=cls.instructor,
            vehiculo=vehiculo,
            tipo_vehiculo=TipoVehiculo.ESTANDAR,
            inicio=a_las(2, 9),
        )
        # Lo de otra escuela no se mezcla.
        otra = crear_escuela("Autoescuela Norte")
        comprar(cls.ana, otra, practicas=20)

    def url(self):
        return reverse("alumnos", args=[self.escuela.slug])

    def avance(self, usuario, **filtros):
        self.client.force_login(usuario)
        respuesta = self.client.get(self.url(), filtros)
        self.assertEqual(respuesta.status_code, 200)
        return {m.usuario.username: m for m in respuesta.context["alumnos"]}

    def test_cuenta_lo_pagado_y_lo_consumido(self):
        ana = self.avance(self.recepcion)["ana"]
        self.assertTrue(ana.aprobado)
        self.assertEqual(ana.compradas, 10)
        self.assertEqual(ana.tomadas, 2)
        # Consumen: 2 tomadas, 1 cancelada tarde y 1 agendada. La cancelada a tiempo no.
        self.assertEqual(ana.consumidas, 4)
        self.assertEqual(ana.disponibles, 6)
        self.assertEqual(ana.avance, 20)
        self.assertEqual(ana.proxima, self.proxima.inicio)

    def test_alumno_sin_nada(self):
        beto = self.avance(self.escuela.dueno)["beto"]
        self.assertFalse(beto.aprobado)
        self.assertEqual(
            (
                beto.compradas,
                beto.tomadas,
                beto.disponibles,
                beto.avance,
                beto.intentos,
            ),
            (0, 0, 0, 0, 0),
        )
        self.assertIsNone(beto.proxima)

    def test_busqueda_sin_acentos_y_filtro_de_examen(self):
        self.assertEqual(list(self.avance(self.recepcion, q="begona")), ["beto"])
        self.assertEqual(list(self.avance(self.recepcion, examen="aprobado")), ["ana"])
        self.assertEqual(
            list(self.avance(self.recepcion, examen="pendiente")), ["beto"]
        )

    def test_el_instructor_no_ve_correos(self):
        self.client.force_login(self.instructor)
        respuesta = self.client.get(self.url())
        self.assertContains(respuesta, "Ana Prueba")
        self.assertNotContains(respuesta, "ana@ejemplo.mx")

    def test_sin_consultas_n_mas_1(self):
        for numero in range(15):
            alumno = agregar_miembro(self.escuela, f"alumno{numero}", Rol.ALUMNO)
            comprar(alumno, self.escuela, practicas=3)
        self.client.force_login(self.recepcion)
        self.client.get(self.url())  # calienta la sesión
        # sesión, usuario, escuela, membresía, conteo para paginar, la lista anotada
        # y los 2 permisos del menú: siempre 8, haya 2 alumnos o 17.
        with self.assertNumQueries(8):
            respuesta = self.client.get(self.url())
        self.assertEqual(len(respuesta.context["alumnos"]), 17)
