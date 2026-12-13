import shutil
import tempfile
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from escuelas.fabricas import agregar_miembro, crear_escuela, imagen_de_prueba
from escuelas.models import Rol

from ..models import Paquete, TipoVehiculo, Vehiculo

MEDIA_PRUEBAS = tempfile.mkdtemp()


def tearDownModule():
    shutil.rmtree(MEDIA_PRUEBAS, ignore_errors=True)


def crear_paquete(
    escuela,
    nombre="Básico",
    tipo=Paquete.Tipo.PRACTICO,
    teoricas=0,
    practicas=10,
    precio="2500.00",
    activo=True,
):
    return Paquete.objects.create(
        escuela=escuela,
        nombre=nombre,
        tipo=tipo,
        clases_teoricas=teoricas,
        clases_practicas=practicas,
        precio=Decimal(precio),
        activo=activo,
    )


def crear_vehiculo(
    escuela, placas="ABC-123", tipo=TipoVehiculo.ESTANDAR, mantenimiento=False
):
    return Vehiculo.objects.create(
        escuela=escuela,
        placas=placas,
        marca="Nissan",
        modelo="Versa",
        anio=2024,
        tipo=tipo,
        en_mantenimiento=mantenimiento,
    )


class EscuelaConRolesMixin:
    """Una escuela con un usuario de cada rol y otra escuela ajena."""

    @classmethod
    def setUpTestData(cls):
        cls.escuela = crear_escuela("Autoescuela Centro")
        cls.direccion = cls.escuela.dueno
        cls.recepcion = agregar_miembro(cls.escuela, "recepcion", Rol.RECEPCION)
        cls.instructor = agregar_miembro(cls.escuela, "instructor", Rol.INSTRUCTOR)
        cls.alumno = agregar_miembro(cls.escuela, "alumno", Rol.ALUMNO)
        cls.otra = crear_escuela("Autoescuela Norte")
        cls.ajeno = cls.otra.dueno

    def revisar_roles(self, url, esperado, metodo="get", datos=None):
        """esperado: {usuario o None (anónimo): código}"""
        for usuario, codigo in esperado.items():
            self.client.logout()
            if usuario:
                self.client.force_login(usuario)
            with self.subTest(usuario=getattr(usuario, "username", "anónimo"), url=url):
                respuesta = getattr(self.client, metodo)(url, datos or {})
                self.assertEqual(respuesta.status_code, codigo)


class PruebasPaquetes(EscuelaConRolesMixin, TestCase):
    def setUp(self):
        self.paquete = crear_paquete(self.escuela)
        self.inactivo = crear_paquete(self.escuela, nombre="Viejo", activo=False)

    def test_lista_por_rol(self):
        url = reverse("paquetes", args=[self.escuela.slug])
        self.revisar_roles(
            url,
            {
                None: 302,
                self.direccion: 200,
                self.recepcion: 200,
                self.instructor: 200,
                self.alumno: 200,
                self.ajeno: 404,
            },
        )

    def test_solo_direccion_ve_los_inactivos(self):
        url = reverse("paquetes", args=[self.escuela.slug])
        self.client.force_login(self.alumno)
        self.assertNotContains(self.client.get(url), "Viejo")
        self.client.force_login(self.direccion)
        self.assertContains(self.client.get(url), "Viejo")

    def test_crear_y_editar_solo_direccion(self):
        esperado = {
            None: 302,
            self.direccion: 200,
            self.recepcion: 403,
            self.instructor: 403,
            self.alumno: 403,
            self.ajeno: 404,
        }
        self.revisar_roles(reverse("nuevo_paquete", args=[self.escuela.slug]), esperado)
        self.revisar_roles(
            reverse("editar_paquete", args=[self.escuela.slug, self.paquete.pk]),
            esperado,
        )

    def test_paquete_de_otra_escuela_404(self):
        ajeno = crear_paquete(self.otra)
        self.client.force_login(self.direccion)
        respuesta = self.client.get(
            reverse("editar_paquete", args=[self.escuela.slug, ajeno.pk])
        )
        self.assertEqual(respuesta.status_code, 404)

    def test_direccion_crea_un_paquete_mixto(self):
        self.client.force_login(self.direccion)
        respuesta = self.client.post(
            reverse("nuevo_paquete", args=[self.escuela.slug]),
            {
                "nombre": "Completo",
                "tipo": "mixto",
                "clases_teoricas": 5,
                "clases_practicas": 10,
                "precio": "3800.00",
                "activo": "on",
            },
        )
        self.assertRedirects(respuesta, reverse("paquetes", args=[self.escuela.slug]))
        paquete = Paquete.objects.get(nombre="Completo")
        self.assertEqual(paquete.escuela, self.escuela)

    def test_direccion_edita_un_paquete(self):
        self.client.force_login(self.direccion)
        respuesta = self.client.post(
            reverse("editar_paquete", args=[self.escuela.slug, self.paquete.pk]),
            self.datos(nombre=self.paquete.nombre, precio="2750.00", activo="on"),
            follow=True,
        )
        self.assertRedirects(respuesta, reverse("paquetes", args=[self.escuela.slug]))
        self.assertContains(respuesta, f"Paquete {self.paquete.nombre} actualizado.")
        self.paquete.refresh_from_db()
        self.assertEqual(str(self.paquete.precio), "2750.00")

    def datos(self, **cambios):
        datos = {
            "nombre": "Nuevo",
            "tipo": "practico",
            "clases_teoricas": 0,
            "clases_practicas": 10,
            "precio": "2000.00",
        }
        datos.update(cambios)
        return datos

    def test_clases_que_no_corresponden_al_tipo(self):
        self.client.force_login(self.direccion)
        url = reverse("nuevo_paquete", args=[self.escuela.slug])
        for cambios in [
            {"tipo": "practico", "clases_teoricas": 2},
            {"tipo": "practico", "clases_practicas": 0},
            {"tipo": "teorico", "clases_practicas": 5},
            {"tipo": "mixto", "clases_teoricas": 0},
        ]:
            with self.subTest(cambios=cambios):
                respuesta = self.client.post(url, self.datos(**cambios))
                self.assertContains(respuesta, "Un paquete teórico solo tiene")
        self.assertFalse(Paquete.objects.filter(nombre="Nuevo").exists())

    def test_precio_minimo_de_stripe(self):
        self.client.force_login(self.direccion)
        url = reverse("nuevo_paquete", args=[self.escuela.slug])
        self.assertContains(
            self.client.post(url, self.datos(precio="9.99")), "El precio mínimo"
        )
        self.client.post(url, self.datos(precio="10.00"))
        self.assertTrue(
            Paquete.objects.filter(nombre="Nuevo", precio=Decimal("10.00")).exists()
        )

    def test_nombre_repetido_en_la_misma_escuela(self):
        self.client.force_login(self.direccion)
        respuesta = self.client.post(
            reverse("nuevo_paquete", args=[self.escuela.slug]),
            self.datos(nombre="Básico"),
        )
        self.assertContains(respuesta, "Ya tienes un paquete con ese nombre")
        crear_paquete(self.otra, nombre="Básico")  # en otra escuela sí se puede

    def test_la_base_de_datos_rechaza_un_paquete_incongruente(self):
        with self.assertRaises(IntegrityError):
            crear_paquete(
                self.escuela,
                nombre="Mal",
                tipo=Paquete.Tipo.TEORICO,
                teoricas=0,
                practicas=5,
            )

    def test_lista_sin_n_mas_1(self):
        for numero in range(5):
            crear_paquete(self.escuela, nombre=f"Extra {numero}")
        self.client.force_login(self.alumno)
        url = reverse("paquetes", args=[self.escuela.slug])
        self.client.get(url)
        # Sesión, usuario, escuela, membresía, 2 de permisos del menú y los paquetes.
        with self.assertNumQueries(7):
            self.client.get(url)


@override_settings(MEDIA_ROOT=MEDIA_PRUEBAS)
class PruebasVehiculos(EscuelaConRolesMixin, TestCase):
    def setUp(self):
        self.vehiculo = crear_vehiculo(self.escuela)

    def url(self, nombre, *args):
        return reverse(nombre, args=[self.escuela.slug, *args])

    def test_lista_y_detalle_solo_personal(self):
        esperado = {
            None: 302,
            self.direccion: 200,
            self.recepcion: 200,
            self.instructor: 200,
            self.alumno: 403,
            self.ajeno: 404,
        }
        self.revisar_roles(self.url("vehiculos"), esperado)
        self.revisar_roles(self.url("detalle_vehiculo", self.vehiculo.pk), esperado)

    def test_registrar_y_editar_solo_direccion(self):
        esperado = {
            None: 302,
            self.direccion: 200,
            self.recepcion: 403,
            self.instructor: 403,
            self.alumno: 403,
            self.ajeno: 404,
        }
        self.revisar_roles(self.url("nuevo_vehiculo"), esperado)
        self.revisar_roles(self.url("editar_vehiculo", self.vehiculo.pk), esperado)

    def test_vehiculo_de_otra_escuela_404(self):
        ajeno = crear_vehiculo(self.otra, placas="XYZ-999")
        self.client.force_login(self.direccion)
        for nombre in ["detalle_vehiculo", "editar_vehiculo"]:
            self.assertEqual(
                self.client.get(self.url(nombre, ajeno.pk)).status_code, 404
            )
        respuesta = self.client.post(
            self.url("mantenimiento_vehiculo", ajeno.pk), {"accion": "entrar"}
        )
        self.assertEqual(respuesta.status_code, 404)
        ajeno.refresh_from_db()
        self.assertFalse(ajeno.en_mantenimiento)

    def datos(self, **cambios):
        datos = {
            "placas": "nue-001",
            "marca": "Kia",
            "modelo": "Rio",
            "anio": 2025,
            "tipo": "automatico",
        }
        datos.update(cambios)
        return datos

    def test_registrar_con_foto_y_tarjeta(self):
        self.client.force_login(self.direccion)
        respuesta = self.client.post(
            self.url("nuevo_vehiculo"),
            self.datos(
                foto=imagen_de_prueba("rio.png", 1600, 1200),
                tarjeta_circulacion=SimpleUploadedFile(
                    "tarjeta.pdf", b"%PDF-1.7 tarjeta", content_type="application/pdf"
                ),
            ),
        )
        vehiculo = Vehiculo.objects.get(placas="NUE-001")
        self.assertRedirects(respuesta, vehiculo.get_absolute_url())
        self.assertEqual(vehiculo.escuela, self.escuela)
        self.assertTrue(vehiculo.miniatura.name.endswith("-mini.jpg"))
        self.assertTrue(vehiculo.tarjeta_circulacion.name.endswith(".pdf"))

    def test_miniatura_en_el_admin(self):
        """La lista de vehículos del admin muestra la miniatura (tema 4.5)."""
        self.client.force_login(self.direccion)
        self.client.post(
            self.url("nuevo_vehiculo"),
            self.datos(foto=imagen_de_prueba("para-admin.png", 1600, 1200)),
        )
        vehiculo = Vehiculo.objects.get(placas="NUE-001")
        administrador = get_user_model().objects.create_superuser(
            "raiz", "raiz@ejemplo.mx", "Clave-segura-2026"
        )
        self.client.force_login(administrador)
        respuesta = self.client.get(reverse("admin:clases_vehiculo_changelist"))
        self.assertContains(respuesta, f'<img src="{vehiculo.miniatura.url}"')

    def test_tarjeta_que_no_es_pdf(self):
        self.client.force_login(self.direccion)
        respuesta = self.client.post(
            self.url("nuevo_vehiculo"),
            self.datos(
                tarjeta_circulacion=SimpleUploadedFile(
                    "tarjeta.pdf", b"MZ no soy pdf", content_type="application/pdf"
                )
            ),
        )
        self.assertContains(respuesta, "no es un PDF válido")
        self.assertFalse(Vehiculo.objects.filter(placas="NUE-001").exists())

    def test_placas_repetidas_aunque_cambien_mayusculas(self):
        self.client.force_login(self.direccion)
        respuesta = self.client.post(
            self.url("nuevo_vehiculo"), self.datos(placas="abc-123")
        )
        self.assertContains(respuesta, "Ya hay un vehículo registrado con esas placas")
        with self.assertRaises(IntegrityError):
            Vehiculo.objects.bulk_create(
                [
                    Vehiculo(
                        escuela=self.otra,
                        placas="abc-123",
                        marca="X",
                        modelo="Y",
                        anio=2020,
                        tipo="estandar",
                    )
                ]
            )

    def test_mantenimiento_por_rol(self):
        url = self.url("mantenimiento_vehiculo", self.vehiculo.pk)
        for usuario in [self.instructor, self.alumno]:
            self.client.force_login(usuario)
            self.assertEqual(
                self.client.post(url, {"accion": "entrar"}).status_code, 403
            )
        self.vehiculo.refresh_from_db()
        self.assertFalse(self.vehiculo.en_mantenimiento)

        self.client.force_login(self.recepcion)
        respuesta = self.client.post(url, {"accion": "entrar"})
        self.assertRedirects(respuesta, self.vehiculo.get_absolute_url())
        self.vehiculo.refresh_from_db()
        self.assertTrue(self.vehiculo.en_mantenimiento)

        self.client.force_login(self.direccion)
        self.client.post(url, {"accion": "salir"})
        self.vehiculo.refresh_from_db()
        self.assertFalse(self.vehiculo.en_mantenimiento)

    def test_mantenimiento_no_acepta_get(self):
        self.client.force_login(self.direccion)
        respuesta = self.client.get(
            self.url("mantenimiento_vehiculo", self.vehiculo.pk)
        )
        self.assertEqual(respuesta.status_code, 405)

    def test_lista_sin_n_mas_1(self):
        for numero in range(5):
            crear_vehiculo(self.escuela, placas=f"EXT-{numero}")
        self.client.force_login(self.instructor)
        self.client.get(self.url("vehiculos"))
        with self.assertNumQueries(7):
            self.client.get(self.url("vehiculos"))
