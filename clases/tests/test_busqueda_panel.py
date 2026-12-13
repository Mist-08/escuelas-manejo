from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from escuelas.fabricas import agregar_miembro, crear_escuela, crear_usuario
from escuelas.models import Escuela, Rol
from examen.models import Intento

from .. import reglas
from ..models import Clase, Compra, Paquete, TipoVehiculo, Vehiculo
from .test_agenda import a_las, aprobar_examen, comprar
from .test_paquetes_vehiculos import crear_paquete, crear_vehiculo


class PruebasDirectorio(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.leon = crear_escuela("Autoescuela León")
        cls.leon.direccion = "Col. Centro, Torreón"
        cls.leon.save()
        crear_paquete(cls.leon, "Intensivo de verano", precio="4200")
        crear_vehiculo(cls.leon, "LEO-001", TipoVehiculo.AUTOMATICO)
        cls.norte = crear_escuela("Conducción del Norte")
        crear_paquete(
            cls.norte,
            "Básico",
            Paquete.Tipo.TEORICO,
            teoricas=5,
            practicas=0,
            precio="900",
        )
        crear_vehiculo(cls.norte, "NOR-001", TipoVehiculo.ESTANDAR)
        cls.pendiente = crear_escuela("Autoescuela Pendiente", aprobada=False)

    def setUp(self):
        cache.clear()

    def buscar(self, **filtros):
        respuesta = self.client.get(reverse("directorio"), filtros)
        self.assertEqual(respuesta.status_code, 200)
        return [escuela.nombre for escuela in respuesta.context["escuelas"]]

    def test_publico_y_solo_aprobadas(self):
        self.assertEqual(self.buscar(), ["Autoescuela León", "Conducción del Norte"])

    def test_busqueda_sin_acentos_ni_mayusculas(self):
        self.assertEqual(self.buscar(q="LEON"), ["Autoescuela León"])
        self.assertEqual(self.buscar(q="conduccion"), ["Conducción del Norte"])
        self.assertEqual(self.buscar(q="torreon"), ["Autoescuela León"])

    def test_busca_tambien_en_los_paquetes_activos(self):
        self.assertEqual(self.buscar(q="intensivo"), ["Autoescuela León"])
        Paquete.objects.filter(nombre="Intensivo de verano").update(activo=False)
        self.assertEqual(self.buscar(q="intensivo"), [])

    def test_filtros_combinables(self):
        self.assertEqual(self.buscar(transmision="automatico"), ["Autoescuela León"])
        self.assertEqual(self.buscar(tipo="teorico"), ["Conducción del Norte"])
        self.assertEqual(self.buscar(precio_max="1000"), ["Conducción del Norte"])
        self.assertEqual(
            self.buscar(precio_max="4200"), ["Autoescuela León", "Conducción del Norte"]
        )
        self.assertEqual(self.buscar(q="autoescuela", transmision="estandar"), [])
        self.assertEqual(
            self.buscar(q="norte", tipo="teorico", precio_max="900"),
            ["Conducción del Norte"],
        )

    def test_vehiculo_en_mantenimiento_no_cuenta_para_el_filtro(self):
        Vehiculo.objects.filter(placas="LEO-001").update(en_mantenimiento=True)
        self.assertEqual(self.buscar(transmision="automatico"), [])

    def test_filtros_invalidos_se_ignoran(self):
        for filtros in [
            {"precio_max": "abc"},
            {"precio_max": "-5"},
            {"precio_max": "NaN"},
            {"transmision": "x"},
            {"tipo": "y"},
        ]:
            self.assertEqual(len(self.buscar(**filtros)), 2)

    def test_paginacion_conserva_los_filtros(self):
        for numero in range(12):
            crear_escuela(f"Autoescuela Sur {numero:02d}")
        respuesta = self.client.get(reverse("directorio"), {"q": "sur"})
        self.assertEqual(len(respuesta.context["escuelas"]), 9)
        self.assertContains(respuesta, "q=sur&amp;page=2")
        segunda = self.client.get(reverse("directorio"), {"q": "sur", "page": 2})
        self.assertEqual(len(segunda.context["escuelas"]), 3)

    def test_la_cache_ahorra_consultas_y_se_invalida(self):
        self.client.get(reverse("directorio"))
        with self.assertNumQueries(1):  # solo el conteo del paginador
            respuesta = self.client.get(reverse("directorio"))
        self.assertContains(respuesta, "Conducción del Norte")
        # Una escuela nueva aprobada aparece en cuanto se guarda.
        crear_escuela("Academia Nueva")
        self.assertContains(self.client.get(reverse("directorio")), "Academia Nueva")
        # Y un cambio de precio también.
        Paquete.objects.filter(nombre="Básico").first().save()
        Paquete.objects.filter(nombre="Básico").update(precio=Decimal("950"))
        Paquete.objects.get(nombre="Básico").save()
        self.assertContains(self.client.get(reverse("directorio")), "$950.00")

    def test_pagina_publica_de_la_escuela(self):
        respuesta = self.client.get(reverse("escuela_publica", args=[self.leon.slug]))
        self.assertContains(respuesta, "Intensivo de verano")
        self.assertEqual(respuesta.context["flota"], {"automatico": 1})
        self.assertEqual(
            self.client.get(
                reverse("escuela_publica", args=[self.pendiente.slug])
            ).status_code,
            404,
        )


class PruebasBusquedaDeClases(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.escuela = crear_escuela("Autoescuela Centro")
        cls.recepcion = agregar_miembro(cls.escuela, "recepcion", Rol.RECEPCION)
        agregar_miembro(cls.escuela, "instructor", Rol.INSTRUCTOR)
        crear_vehiculo(cls.escuela, "BUS-001", TipoVehiculo.ESTANDAR)
        cls.jose = agregar_miembro(cls.escuela, "jose", Rol.ALUMNO)
        cls.jose.first_name, cls.jose.last_name = "José", "Muñoz"
        cls.jose.save()
        cls.ana = agregar_miembro(cls.escuela, "ana", Rol.ALUMNO)
        for numero, alumno in enumerate([cls.jose, cls.ana]):
            aprobar_examen(alumno, cls.escuela)
            comprar(alumno, cls.escuela)
            reglas.agendar(
                cls.escuela, alumno, "estandar", a_las(3 + numero, 10), alumno
            )

    def test_busqueda_sin_acentos(self):
        self.client.force_login(self.recepcion)
        url = reverse("clases", args=[self.escuela.slug])
        for texto in ["jose", "MUNOZ", "jose@ejemplo"]:
            respuesta = self.client.get(url, {"q": texto})
            self.assertEqual(
                [c.alumno for c in respuesta.context["clases"]], [self.jose], texto
            )
        respuesta = self.client.get(url, {"q": "bus-001"})
        self.assertEqual(len(respuesta.context["clases"]), 2)

    def test_el_alumno_no_ve_el_buscador(self):
        self.client.force_login(self.ana)
        respuesta = self.client.get(reverse("clases", args=[self.escuela.slug]))
        self.assertNotContains(respuesta, 'name="q"')


class PruebasIndicadores(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.escuela = crear_escuela("Autoescuela Centro")
        cls.direccion = cls.escuela.dueno
        cls.recepcion = agregar_miembro(cls.escuela, "recepcion", Rol.RECEPCION)
        cls.instructor = agregar_miembro(cls.escuela, "instructor", Rol.INSTRUCTOR)
        cls.alumno = agregar_miembro(cls.escuela, "alumno", Rol.ALUMNO)
        cls.auto = crear_vehiculo(cls.escuela, "IND-001", TipoVehiculo.ESTANDAR)
        crear_vehiculo(cls.escuela, "IND-002", TipoVehiculo.AUTOMATICO)
        cls.otra = crear_escuela("Autoescuela Norte")
        cls.ajeno = cls.otra.dueno
        aprobar_examen(cls.alumno, cls.escuela)
        compra = comprar(cls.alumno, cls.escuela)
        Compra.objects.filter(pk=compra.pk).update(
            pagada=timezone.now(), metodo=Compra.Metodo.TARJETA
        )
        # Una compra pagada en otra escuela no debe sumar.
        ajeno = agregar_miembro(cls.otra, "alumno_norte", Rol.ALUMNO)
        otra = comprar(ajeno, cls.otra)
        Compra.objects.filter(pk=otra.pk).update(pagada=timezone.now())

    def url(self, **parametros):
        return reverse("indicadores", args=[self.escuela.slug])

    def test_solo_direccion(self):
        for usuario, codigo in [
            (self.direccion, 200),
            (self.recepcion, 403),
            (self.instructor, 403),
            (self.alumno, 403),
            (self.ajeno, 404),
        ]:
            self.client.force_login(usuario)
            with self.subTest(usuario=usuario.username):
                self.assertEqual(self.client.get(self.url()).status_code, codigo)

    def test_cifras_del_mes(self):
        ahora = timezone.localtime()
        inicio = ahora.replace(hour=10, minute=0, second=0, microsecond=0)
        tomada = Clase.objects.create(
            escuela=self.escuela,
            alumno=self.alumno,
            instructor=self.instructor,
            vehiculo=self.auto,
            tipo_vehiculo="estandar",
            inicio=inicio.replace(day=1),
            estado=Clase.Estado.TOMADA,
        )
        Clase.objects.create(
            escuela=self.escuela,
            alumno=self.alumno,
            instructor=self.instructor,
            vehiculo=self.auto,
            tipo_vehiculo="estandar",
            inicio=inicio.replace(day=1, hour=12),
            estado=Clase.Estado.CANCELADA,
        )
        # Del mes anterior: no cuenta.
        Clase.objects.create(
            escuela=self.escuela,
            alumno=self.alumno,
            instructor=self.instructor,
            vehiculo=self.auto,
            tipo_vehiculo="estandar",
            inicio=inicio.replace(day=1) - timedelta(days=3),
            estado=Clase.Estado.TOMADA,
        )
        self.client.force_login(self.direccion)
        contexto = self.client.get(self.url(), {"mes": ahora.strftime("%Y-%m")}).context
        self.assertEqual(
            (contexto["resumen"]["total"], contexto["resumen"]["tomada"]), (2, 1)
        )
        self.assertEqual(contexto["ingresos"]["total"], Decimal("2500.00"))
        self.assertEqual(contexto["ingresos"]["tarjeta"], Decimal("2500.00"))
        instructor = contexto["por_instructor"][0]
        self.assertEqual((instructor.tomadas, instructor.canceladas), (1, 1))
        vehiculo = next(v for v in contexto["por_vehiculo"] if v == self.auto)
        self.assertEqual(vehiculo.horas, 1)
        self.assertGreater(vehiculo.uso, 0)
        self.assertEqual(
            (contexto["examen"]["intentos"], contexto["examen"]["aprobados"]), (1, 1)
        )
        anterior = (inicio.replace(day=1) - timedelta(days=3)).strftime("%Y-%m")
        contexto = self.client.get(self.url(), {"mes": anterior}).context
        self.assertEqual(contexto["resumen"]["tomada"], 1)
        self.assertEqual(contexto["ingresos"]["total"], 0)

    def test_mes_invalido_usa_el_actual(self):
        self.client.force_login(self.direccion)
        for mes in ["abc", "2026-13", ""]:
            respuesta = self.client.get(self.url(), {"mes": mes})
            self.assertEqual(
                respuesta.context["mes"], timezone.localdate().replace(day=1)
            )

    def test_sin_n_mas_1(self):
        for numero in range(4):
            agregar_miembro(self.escuela, f"inst{numero}", Rol.INSTRUCTOR)
            crear_vehiculo(self.escuela, f"EXT-{numero}", TipoVehiculo.ESTANDAR)
        self.client.force_login(self.direccion)
        self.client.get(self.url())
        # Sesión, usuario, escuela, membresía, 2 de permisos del menú y 6 del panel, sin
        # importar cuántos instructores o vehículos haya.
        with self.assertNumQueries(12):
            self.client.get(self.url())


class PruebasInicioDeLaEscuela(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.escuela = crear_escuela("Autoescuela Centro")
        cls.instructor = agregar_miembro(cls.escuela, "instructor", Rol.INSTRUCTOR)
        cls.alumno = agregar_miembro(cls.escuela, "alumno", Rol.ALUMNO)
        crear_vehiculo(cls.escuela, "INI-001", TipoVehiculo.ESTANDAR)
        aprobar_examen(cls.alumno, cls.escuela)
        comprar(cls.alumno, cls.escuela)
        cls.clase = reglas.agendar(
            cls.escuela, cls.alumno, "estandar", a_las(2, 9), cls.alumno
        )

    def test_alumno_ve_su_saldo_y_sus_clases(self):
        self.client.force_login(self.alumno)
        respuesta = self.client.get(reverse("panel_escuela", args=[self.escuela.slug]))
        self.assertContains(respuesta, "9 disponibles")
        self.assertContains(
            respuesta, reverse("detalle_clase", args=[self.escuela.slug, self.clase.pk])
        )

    def test_instructor_ve_las_que_imparte(self):
        self.client.force_login(self.instructor)
        respuesta = self.client.get(reverse("panel_escuela", args=[self.escuela.slug]))
        self.assertContains(respuesta, self.alumno.nombre_visible)
        self.assertNotContains(respuesta, self.alumno.email)
        self.assertNotContains(respuesta, "disponibles")

    def test_direccion_ve_el_aviso_de_por_reprogramar(self):
        reglas.vehiculo_a_mantenimiento(
            Vehiculo.objects.get(placas="INI-001"), self.escuela.dueno
        )
        self.client.force_login(self.escuela.dueno)
        respuesta = self.client.get(reverse("panel_escuela", args=[self.escuela.slug]))
        self.assertContains(respuesta, "Hay 1 clase por reprogramar")
        self.assertContains(respuesta, reverse("indicadores", args=[self.escuela.slug]))
