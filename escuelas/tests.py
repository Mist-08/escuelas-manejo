import re
import shutil
import tempfile
import uuid
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import Group, Permission
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .archivos import validar_pdf
from .fabricas import (
    CLAVE,
    agregar_miembro,
    crear_escuela,
    crear_usuario,
    imagen_de_prueba,
)
from .models import Escuela, Invitacion, Membresia, Rol

MEDIA_PRUEBAS = tempfile.mkdtemp()


def tearDownModule():
    shutil.rmtree(MEDIA_PRUEBAS, ignore_errors=True)


@override_settings(MEDIA_ROOT=MEDIA_PRUEBAS)
class PruebasRegistroDeEscuelas(TestCase):
    def setUp(self):
        self.usuario = crear_usuario("ana")

    def test_anonimo_va_a_iniciar_sesion(self):
        for nombre in ["mis_escuelas", "registrar_escuela"]:
            respuesta = self.client.get(reverse(nombre))
            self.assertRedirects(
                respuesta, f"{reverse('account_login')}?next={reverse(nombre)}"
            )

    def test_registrar_queda_pendiente_y_el_dueno_es_direccion(self):
        self.client.force_login(self.usuario)
        respuesta = self.client.post(
            reverse("registrar_escuela"),
            {
                "nombre": "Autoescuela Las Torres",
                "direccion": "Blvd. Independencia 50",
                "telefono": "8717654321",
                "logo": imagen_de_prueba(),
            },
        )
        self.assertRedirects(respuesta, reverse("mis_escuelas"))
        escuela = Escuela.objects.get()
        self.assertEqual(escuela.slug, "autoescuela-las-torres")
        self.assertEqual(escuela.estado, Escuela.Estado.PENDIENTE)
        self.assertEqual(escuela.dueno, self.usuario)
        self.assertTrue(
            Membresia.objects.filter(
                usuario=self.usuario, escuela=escuela, rol=Rol.DIRECCION
            ).exists()
        )
        # La miniatura se genera con Pillow y no pasa de 320 px.
        self.assertTrue(escuela.miniatura.name.endswith("-mini.jpg"))
        with escuela.miniatura.open() as miniatura:
            from PIL import Image

            self.assertLessEqual(max(Image.open(miniatura).size), 320)

    def test_slug_repetido_recibe_numero(self):
        crear_escuela("Autoescuela Centro")
        segunda = crear_escuela("Autoescuela Centro")
        self.assertEqual(segunda.slug, "autoescuela-centro-2")

    def test_logo_que_no_es_imagen_se_rechaza(self):
        self.client.force_login(self.usuario)
        respuesta = self.client.post(
            reverse("registrar_escuela"),
            {
                "nombre": "Falsa",
                "direccion": "X",
                "telefono": "1",
                "logo": SimpleUploadedFile(
                    "logo.png", b"no soy imagen", content_type="image/png"
                ),
            },
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Escuela.objects.exists())

    def test_escuela_pendiente_no_abre_su_panel(self):
        escuela = crear_escuela(dueno=self.usuario, aprobada=False)
        self.client.force_login(self.usuario)
        respuesta = self.client.get(reverse("panel_escuela", args=[escuela.slug]))
        self.assertEqual(respuesta.status_code, 404)
        respuesta = self.client.get(reverse("mis_escuelas"))
        self.assertContains(respuesta, "Pendiente de aprobación")


class PruebasAprobacion(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("crear_grupos", stdout=None)
        cls.revisor = crear_usuario("revisor")
        cls.revisor.groups.add(Group.objects.get(name="Plataforma"))
        cls.cualquiera = crear_usuario("cualquiera")

    def setUp(self):
        self.escuela = crear_escuela("Autoescuela Norte", aprobada=False)

    def test_grupo_plataforma_tiene_el_permiso_propio(self):
        permiso = Permission.objects.get(codename="aprobar_escuela")
        self.assertIn(permiso, Group.objects.get(name="Plataforma").permissions.all())

    def test_sin_permiso_recibe_403(self):
        self.client.force_login(self.cualquiera)
        self.assertEqual(
            self.client.get(reverse("escuelas_pendientes")).status_code, 403
        )
        respuesta = self.client.post(
            reverse("decidir_escuela", args=[self.escuela.pk]), {"decision": "aprobar"}
        )
        self.assertEqual(respuesta.status_code, 403)
        self.escuela.refresh_from_db()
        self.assertEqual(self.escuela.estado, Escuela.Estado.PENDIENTE)

    def test_menu_solo_muestra_por_aprobar_a_la_plataforma(self):
        self.client.force_login(self.cualquiera)
        self.assertNotContains(
            self.client.get(reverse("inicio")), reverse("escuelas_pendientes")
        )
        self.client.force_login(self.revisor)
        self.assertContains(
            self.client.get(reverse("inicio")), reverse("escuelas_pendientes")
        )

    def test_aprobar_avisa_al_dueno_en_texto_y_html(self):
        self.client.force_login(self.revisor)
        self.assertContains(
            self.client.get(reverse("escuelas_pendientes")), "Autoescuela Norte"
        )
        respuesta = self.client.post(
            reverse("decidir_escuela", args=[self.escuela.pk]), {"decision": "aprobar"}
        )
        self.assertRedirects(respuesta, reverse("escuelas_pendientes"))
        self.escuela.refresh_from_db()
        self.assertEqual(self.escuela.estado, Escuela.Estado.APROBADA)
        self.assertEqual(len(mail.outbox), 1)
        correo = mail.outbox[0]
        self.assertEqual(correo.to, [self.escuela.dueno.email])
        self.assertIn("aprobada", correo.subject)
        self.assertIn(f"/o/{self.escuela.slug}/", correo.body)
        self.assertEqual(correo.alternatives[0].mimetype, "text/html")

    def test_rechazar_exige_motivo(self):
        self.client.force_login(self.revisor)
        url = reverse("decidir_escuela", args=[self.escuela.pk])
        self.client.post(url, {"decision": "rechazar"})
        self.escuela.refresh_from_db()
        self.assertEqual(self.escuela.estado, Escuela.Estado.PENDIENTE)
        self.client.post(url, {"decision": "rechazar", "motivo": "Datos incompletos"})
        self.escuela.refresh_from_db()
        self.assertEqual(self.escuela.estado, Escuela.Estado.RECHAZADA)
        self.assertIn("Datos incompletos", mail.outbox[0].body)

    def test_no_se_decide_dos_veces(self):
        self.client.force_login(self.revisor)
        url = reverse("decidir_escuela", args=[self.escuela.pk])
        self.client.post(url, {"decision": "aprobar"})
        self.client.post(url, {"decision": "rechazar", "motivo": "Tarde"})
        self.escuela.refresh_from_db()
        self.assertEqual(self.escuela.estado, Escuela.Estado.APROBADA)
        self.assertEqual(len(mail.outbox), 1)


class PruebasAislamientoYRoles(TestCase):
    """Una escuela no ve nada de otra (404) y cada rol solo lo suyo (403)."""

    @classmethod
    def setUpTestData(cls):
        cls.centro = crear_escuela("Autoescuela Centro")
        cls.norte = crear_escuela("Autoescuela Norte")
        cls.direccion_centro = cls.centro.dueno
        cls.recepcion = agregar_miembro(cls.centro, "recepcion", Rol.RECEPCION)
        cls.instructor = agregar_miembro(cls.centro, "instructor", Rol.INSTRUCTOR)
        cls.alumno = agregar_miembro(cls.centro, "alumno", Rol.ALUMNO)
        cls.ajeno = agregar_miembro(cls.norte, "ajeno", Rol.DIRECCION)

    def url(self, nombre, escuela=None):
        return reverse(nombre, args=[(escuela or self.centro).slug])

    def test_anonimo_va_a_iniciar_sesion(self):
        for nombre in ["panel_escuela", "miembros", "invitar"]:
            respuesta = self.client.get(self.url(nombre))
            self.assertEqual(respuesta.status_code, 302)
            self.assertIn(reverse("account_login"), respuesta["Location"])

    def test_miembro_de_otra_escuela_recibe_404(self):
        self.client.force_login(self.ajeno)
        for nombre in ["panel_escuela", "miembros", "invitar"]:
            self.assertEqual(self.client.get(self.url(nombre)).status_code, 404)

    def test_escuela_inexistente_404(self):
        self.client.force_login(self.ajeno)
        self.assertEqual(
            self.client.get(reverse("panel_escuela", args=["no-existe"])).status_code,
            404,
        )

    def test_panel_para_cualquier_miembro(self):
        for usuario in [
            self.direccion_centro,
            self.recepcion,
            self.instructor,
            self.alumno,
        ]:
            self.client.force_login(usuario)
            self.assertEqual(
                self.client.get(self.url("panel_escuela")).status_code, 200
            )

    def test_miembros_solo_direccion_y_recepcion(self):
        esperado = {
            self.direccion_centro: 200,
            self.recepcion: 200,
            self.instructor: 403,
            self.alumno: 403,
        }
        for usuario, codigo in esperado.items():
            self.client.force_login(usuario)
            with self.subTest(usuario=usuario.username):
                self.assertEqual(
                    self.client.get(self.url("miembros")).status_code, codigo
                )
                self.assertEqual(
                    self.client.get(self.url("invitar")).status_code, codigo
                )

    def test_menu_de_la_escuela_segun_rol(self):
        self.client.force_login(self.alumno)
        self.assertNotContains(
            self.client.get(self.url("panel_escuela")), self.url("miembros")
        )
        self.client.force_login(self.recepcion)
        self.assertContains(
            self.client.get(self.url("panel_escuela")), self.url("miembros")
        )

    def test_roles_distintos_en_dos_escuelas(self):
        """El alumno del Centro es instructor en el Norte: en cada una ve lo suyo."""
        Membresia.objects.create(
            usuario=self.alumno, escuela=self.norte, rol=Rol.INSTRUCTOR
        )
        self.client.force_login(self.alumno)
        self.assertEqual(self.client.get(self.url("miembros")).status_code, 403)
        self.assertEqual(
            self.client.get(self.url("miembros", self.norte)).status_code, 403
        )
        Membresia.objects.filter(usuario=self.alumno, escuela=self.norte).update(
            rol=Rol.RECEPCION
        )
        self.assertEqual(
            self.client.get(self.url("miembros", self.norte)).status_code, 200
        )
        self.assertEqual(self.client.get(self.url("miembros")).status_code, 403)
        respuesta = self.client.get(reverse("mis_escuelas"))
        self.assertContains(respuesta, "Autoescuela Centro")
        self.assertContains(respuesta, "Autoescuela Norte")

    def test_lista_de_miembros_solo_de_su_escuela(self):
        self.client.force_login(self.direccion_centro)
        respuesta = self.client.get(self.url("miembros"))
        self.assertContains(respuesta, self.alumno.email)
        self.assertNotContains(respuesta, self.ajeno.email)

    def test_lista_de_miembros_sin_n_mas_1(self):
        for numero in range(5):
            agregar_miembro(self.centro, f"extra{numero}", Rol.ALUMNO)
        self.client.force_login(self.direccion_centro)
        self.client.get(self.url("miembros"))
        # Sesión, usuario, escuela, membresía, 2 de permisos del menú, miembros e invitaciones:
        # siempre 8, sin importar cuántos miembros haya.
        with self.assertNumQueries(8):
            self.client.get(self.url("miembros"))

    def test_una_membresia_por_escuela_en_la_base_de_datos(self):
        with self.assertRaises(IntegrityError):
            Membresia.objects.create(
                usuario=self.alumno, escuela=self.centro, rol=Rol.INSTRUCTOR
            )


class PruebasInvitaciones(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.escuela = crear_escuela("Autoescuela Centro")
        cls.direccion = cls.escuela.dueno
        cls.recepcion = agregar_miembro(cls.escuela, "recepcion", Rol.RECEPCION)
        cls.invitado = crear_usuario("invitado")

    def invitar(self, usuario, correo="invitado@ejemplo.mx", rol=Rol.INSTRUCTOR):
        self.client.force_login(usuario)
        return self.client.post(
            reverse("invitar", args=[self.escuela.slug]), {"correo": correo, "rol": rol}
        )

    def enlace_del_correo(self):
        return re.search(
            r"https?://[^/]+(/invitaciones/[0-9a-f-]+/)", mail.outbox[-1].body
        ).group(1)

    def test_direccion_invita_y_el_invitado_acepta_desde_el_correo(self):
        respuesta = self.invitar(self.direccion)
        self.assertRedirects(respuesta, reverse("miembros", args=[self.escuela.slug]))
        self.assertEqual(mail.outbox[0].to, ["invitado@ejemplo.mx"])
        self.assertIn("Autoescuela Centro", mail.outbox[0].subject)
        self.assertEqual(mail.outbox[0].alternatives[0].mimetype, "text/html")
        enlace = self.enlace_del_correo()

        self.client.force_login(self.invitado)
        self.assertContains(self.client.get(enlace), "Aceptar invitación")
        respuesta = self.client.post(enlace)
        self.assertRedirects(
            respuesta, reverse("panel_escuela", args=[self.escuela.slug])
        )
        membresia = Membresia.objects.get(usuario=self.invitado, escuela=self.escuela)
        self.assertEqual(membresia.rol, Rol.INSTRUCTOR)
        self.assertIsNotNone(Invitacion.objects.get().aceptada)

    def test_el_enlace_sirve_una_sola_vez(self):
        self.invitar(self.direccion)
        enlace = self.enlace_del_correo()
        self.client.force_login(self.invitado)
        self.client.post(enlace)
        Membresia.objects.filter(usuario=self.invitado).delete()
        respuesta = self.client.post(enlace, follow=True)
        self.assertContains(respuesta, "ya se usó")
        self.assertFalse(Membresia.objects.filter(usuario=self.invitado).exists())

    def test_otro_usuario_no_puede_usar_la_invitacion(self):
        self.invitar(self.direccion)
        intruso = crear_usuario("intruso")
        self.client.force_login(intruso)
        respuesta = self.client.post(self.enlace_del_correo(), follow=True)
        self.assertContains(respuesta, "es para otro correo")
        self.assertFalse(Membresia.objects.filter(usuario=intruso).exists())

    def test_invitacion_vencida(self):
        self.invitar(self.direccion)
        Invitacion.objects.update(creada=timezone.now() - timedelta(days=7))
        self.client.force_login(self.invitado)
        respuesta = self.client.post(self.enlace_del_correo(), follow=True)
        self.assertContains(respuesta, "ya venció")
        self.assertFalse(Membresia.objects.filter(usuario=self.invitado).exists())

    def test_invitacion_vigente_un_minuto_antes_de_vencer(self):
        self.invitar(self.direccion)
        Invitacion.objects.update(
            creada=timezone.now() - timedelta(days=7) + timedelta(minutes=1)
        )
        self.client.force_login(self.invitado)
        self.client.post(self.enlace_del_correo())
        self.assertTrue(Membresia.objects.filter(usuario=self.invitado).exists())

    def test_recepcion_solo_invita_alumnos(self):
        respuesta = self.invitar(self.recepcion, rol=Rol.DIRECCION)
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Invitacion.objects.exists())
        self.invitar(self.recepcion, rol=Rol.ALUMNO)
        self.assertEqual(Invitacion.objects.get().rol, Rol.ALUMNO)

    def test_no_se_invita_a_un_miembro_ni_dos_veces(self):
        respuesta = self.invitar(self.direccion, correo=self.recepcion.email)
        self.assertContains(respuesta, "ya es miembro")
        self.invitar(self.direccion)
        respuesta = self.invitar(self.direccion, correo="INVITADO@ejemplo.mx")
        self.assertContains(respuesta, "invitación pendiente")
        self.assertEqual(Invitacion.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 1)

    def test_invitacion_pendiente_unica_en_la_base_de_datos(self):
        Invitacion.objects.create(
            escuela=self.escuela,
            correo="x@ejemplo.mx",
            rol=Rol.ALUMNO,
            invitada_por=self.direccion,
        )
        with self.assertRaises(IntegrityError):
            Invitacion.objects.create(
                escuela=self.escuela,
                correo="X@ejemplo.mx",
                rol=Rol.ALUMNO,
                invitada_por=self.direccion,
            )

    def test_doble_envio_no_duplica_la_membresia(self):
        self.invitar(self.direccion)
        enlace = self.enlace_del_correo()
        self.client.force_login(self.invitado)
        self.client.post(enlace)
        self.client.post(enlace)
        self.assertEqual(Membresia.objects.filter(usuario=self.invitado).count(), 1)

    def test_invitacion_inexistente_404(self):
        self.client.force_login(self.invitado)
        respuesta = self.client.get(reverse("aceptar_invitacion", args=[uuid.uuid4()]))
        self.assertEqual(respuesta.status_code, 404)

    def test_anonimo_inicia_sesion_y_regresa_a_la_invitacion(self):
        self.invitar(self.direccion)
        enlace = self.enlace_del_correo()
        self.client.logout()
        respuesta = self.client.get(enlace)
        self.assertRedirects(respuesta, f"{reverse('account_login')}?next={enlace}")


class PruebasArchivos(TestCase):
    def pdf(self, contenido=b"%PDF-1.7 prueba", nombre="tarjeta.pdf"):
        return SimpleUploadedFile(nombre, contenido, content_type="application/pdf")

    def test_pdf_valido(self):
        validar_pdf(self.pdf())

    def test_extension_distinta(self):
        with self.assertRaises(ValidationError):
            validar_pdf(self.pdf(nombre="tarjeta.exe"))

    def test_contenido_que_no_es_pdf(self):
        with self.assertRaises(ValidationError):
            validar_pdf(self.pdf(contenido=b"MZ ejecutable"))

    def test_pdf_demasiado_grande(self):
        with self.assertRaises(ValidationError):
            validar_pdf(self.pdf(contenido=b"%PDF-" + b"0" * (3 * 1024 * 1024)))


class PruebasCancelarInvitacion(TestCase):
    """DeleteView: cancelar una invitación pendiente desde Miembros."""

    @classmethod
    def setUpTestData(cls):
        cls.escuela = crear_escuela("Autoescuela Centro")
        cls.direccion = cls.escuela.dueno
        cls.recepcion = agregar_miembro(cls.escuela, "recepcion", Rol.RECEPCION)
        cls.otra = crear_escuela("Autoescuela Norte")

    def setUp(self):
        self.de_alumno = Invitacion.objects.create(
            escuela=self.escuela,
            correo="nuevo@ejemplo.mx",
            rol=Rol.ALUMNO,
            invitada_por=self.direccion,
        )
        self.de_instructor = Invitacion.objects.create(
            escuela=self.escuela,
            correo="profe@ejemplo.mx",
            rol=Rol.INSTRUCTOR,
            invitada_por=self.direccion,
        )

    def url(self, invitacion, escuela=None):
        return reverse(
            "cancelar_invitacion", args=[(escuela or self.escuela).slug, invitacion.pk]
        )

    def test_direccion_cancela_y_el_enlace_deja_de_servir(self):
        self.client.force_login(self.direccion)
        respuesta = self.client.post(self.url(self.de_instructor), follow=True)
        self.assertRedirects(respuesta, reverse("miembros", args=[self.escuela.slug]))
        self.assertContains(respuesta, "Cancelamos la invitación a profe@ejemplo.mx.")
        self.assertFalse(Invitacion.objects.filter(pk=self.de_instructor.pk).exists())
        invitado = crear_usuario("profe")
        self.client.force_login(invitado)
        self.assertEqual(
            self.client.get(self.de_instructor.get_absolute_url()).status_code, 404
        )

    def test_confirmacion_antes_de_borrar(self):
        self.client.force_login(self.direccion)
        respuesta = self.client.get(self.url(self.de_alumno))
        self.assertContains(respuesta, "¿Cancelar la invitación?")
        self.assertTrue(Invitacion.objects.filter(pk=self.de_alumno.pk).exists())

    def test_recepcion_solo_cancela_invitaciones_de_alumnos(self):
        self.client.force_login(self.recepcion)
        self.assertEqual(self.client.post(self.url(self.de_alumno)).status_code, 302)
        self.assertEqual(
            self.client.post(self.url(self.de_instructor)).status_code, 404
        )
        self.assertTrue(Invitacion.objects.filter(pk=self.de_instructor.pk).exists())

    def test_aceptada_o_de_otra_escuela_responde_404(self):
        self.de_alumno.aceptada = timezone.now()
        self.de_alumno.save()
        self.client.force_login(self.direccion)
        self.assertEqual(self.client.post(self.url(self.de_alumno)).status_code, 404)
        self.client.force_login(self.otra.dueno)
        self.assertEqual(
            self.client.post(self.url(self.de_instructor, self.otra)).status_code, 404
        )
        self.assertEqual(Invitacion.objects.count(), 2)
