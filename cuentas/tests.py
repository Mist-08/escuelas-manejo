import re

from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialApp
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse


class PruebasUsuarioPersonalizado(TestCase):
    def test_crear_usuario(self):
        usuario = get_user_model().objects.create_user(
            username="ana", email="ana@ejemplo.mx", password="Clave-segura-2026"
        )
        self.assertEqual(usuario.email, "ana@ejemplo.mx")
        self.assertTrue(usuario.is_active)
        self.assertFalse(usuario.is_staff)
        self.assertFalse(usuario.is_superuser)

    def test_crear_superusuario(self):
        admin = get_user_model().objects.create_superuser(
            username="admin", email="admin@ejemplo.mx", password="Clave-segura-2026"
        )
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.is_superuser)


class PruebasRegistro(TestCase):
    def setUp(self):
        cache.clear()
        self.respuesta = self.client.get(reverse("account_signup"))

    def test_plantilla_registro(self):
        self.assertEqual(self.respuesta.status_code, 200)
        self.assertTemplateUsed(self.respuesta, "account/signup.html")
        self.assertTemplateUsed(self.respuesta, "_base.html")
        self.assertContains(self.respuesta, 'name="email"')
        self.assertNotContains(self.respuesta, 'name="username"')

    def test_registro_pide_confirmar_correo(self):
        respuesta = self.client.post(
            reverse("account_signup"),
            {
                "first_name": "Lucía",
                "last_name": "Ramírez",
                "email": "lectora@ejemplo.mx",
                "password1": "Clave-segura-2026",
                "password2": "Clave-segura-2026",
            },
        )
        self.assertRedirects(respuesta, reverse("account_email_verification_sent"))
        self.assertFalse(respuesta.wsgi_request.user.is_authenticated)
        self.assertTrue(
            get_user_model().objects.filter(email="lectora@ejemplo.mx").exists()
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].subject,
            f"{settings.ACCOUNT_EMAIL_SUBJECT_PREFIX}Confirma tu correo electrónico",
        )
        self.assertEqual(mail.outbox[0].from_email, settings.DEFAULT_FROM_EMAIL)


class PruebasIngreso(TestCase):
    def setUp(self):
        cache.clear()
        usuario = get_user_model().objects.create_user(
            username="ana", email="ana@ejemplo.mx", password="Clave-segura-2026"
        )
        EmailAddress.objects.create(
            user=usuario, email=usuario.email, verified=True, primary=True
        )

    def test_ingreso_con_email(self):
        respuesta = self.client.post(
            reverse("account_login"),
            {"login": "ana@ejemplo.mx", "password": "Clave-segura-2026"},
        )
        self.assertRedirects(respuesta, reverse("inicio"))
        respuesta = self.client.get(reverse("inicio"))
        # Sin nombre todavía, se muestra su usuario, no su correo.
        self.assertContains(respuesta, "Hola, ana.")

    def test_ingreso_sin_confirmar_no_entra(self):
        EmailAddress.objects.update(verified=False)
        respuesta = self.client.post(
            reverse("account_login"),
            {"login": "ana@ejemplo.mx", "password": "Clave-segura-2026"},
        )
        self.assertRedirects(respuesta, reverse("account_email_verification_sent"))
        self.assertFalse(respuesta.wsgi_request.user.is_authenticated)

    def test_bloqueo_tras_cinco_intentos_fallidos(self):
        url = reverse("account_login")
        for _ in range(5):
            self.client.post(url, {"login": "ana@ejemplo.mx", "password": "otra-clave"})
        respuesta = self.client.post(
            url, {"login": "ana@ejemplo.mx", "password": "Clave-segura-2026"}
        )
        self.assertContains(respuesta, "Demasiados intentos fallidos")
        self.assertFalse(respuesta.wsgi_request.user.is_authenticated)


class PruebasCorreo(TestCase):
    def setUp(self):
        cache.clear()

    def enlace_del_correo(self):
        return re.search(r"http://testserver(\S+)", mail.outbox[-1].body).group(1)

    def test_confirmar_correo(self):
        self.client.post(
            reverse("account_signup"),
            {
                "first_name": "Lucía",
                "last_name": "Ramírez",
                "email": "lectora@ejemplo.mx",
                "password1": "Clave-segura-2026",
                "password2": "Clave-segura-2026",
            },
        )
        enlace = self.enlace_del_correo()
        respuesta = self.client.get(enlace)
        self.assertContains(respuesta, "¿Confirmas que")
        respuesta = self.client.post(enlace)
        self.assertRedirects(respuesta, reverse("inicio"))
        self.assertTrue(respuesta.wsgi_request.user.is_authenticated)
        self.assertTrue(EmailAddress.objects.get(email="lectora@ejemplo.mx").verified)

    def test_enlace_invalido(self):
        respuesta = self.client.get(reverse("account_confirm_email", args=["xyz"]))
        self.assertContains(respuesta, "no es válido")

    def test_reiniciar_contrasena(self):
        usuario = get_user_model().objects.create_user(
            username="ana", email="ana@ejemplo.mx", password="Clave-vieja-2026"
        )
        EmailAddress.objects.create(
            user=usuario, email=usuario.email, verified=True, primary=True
        )
        respuesta = self.client.post(
            reverse("account_reset_password"), {"email": "ana@ejemplo.mx"}
        )
        self.assertRedirects(respuesta, reverse("account_reset_password_done"))
        self.assertEqual(
            mail.outbox[0].subject,
            f"{settings.ACCOUNT_EMAIL_SUBJECT_PREFIX}Restablece tu contraseña",
        )
        respuesta = self.client.get(self.enlace_del_correo(), follow=True)
        formulario = respuesta.redirect_chain[-1][0]
        respuesta = self.client.post(
            formulario,
            {"password1": "Clave-nueva-2026", "password2": "Clave-nueva-2026"},
        )
        self.assertRedirects(respuesta, reverse("account_reset_password_from_key_done"))
        usuario.refresh_from_db()
        self.assertTrue(usuario.check_password("Clave-nueva-2026"))


@override_settings(SOCIALACCOUNT_PROVIDERS={})
class PruebasRedesSociales(TestCase):
    def test_sin_aplicaciones_no_hay_botones(self):
        respuesta = self.client.get(reverse("account_login"))
        self.assertNotContains(respuesta, "Continuar con")

    def test_boton_de_github(self):
        SocialApp.objects.create(
            provider="github",
            name="GitHub",
            client_id="id-de-prueba",
            secret="secreto-de-prueba",
        )
        respuesta = self.client.get(reverse("account_login"))
        self.assertContains(respuesta, "Continuar con GitHub")

    def test_los_cuatro_proveedores_del_curso(self):
        """Discord, GitHub, GitLab y Google: cada uno con su botón y su ícono."""
        for proveedor, nombre in [
            ("discord", "Discord"),
            ("github", "GitHub"),
            ("gitlab", "GitLab"),
            ("google", "Google"),
        ]:
            SocialApp.objects.create(
                provider=proveedor,
                name=nombre,
                client_id=f"id-{proveedor}",
                secret="secreto",
            )
        respuesta = self.client.get(reverse("account_login"))
        for proveedor, nombre in [
            ("discord", "Discord"),
            ("github", "GitHub"),
            ("gitlab", "GitLab"),
            ("google", "Google"),
        ]:
            with self.subTest(proveedor=proveedor):
                self.assertContains(respuesta, f"Continuar con {nombre}")
                self.assertContains(respuesta, f"bi bi-{proveedor}")
                self.assertContains(respuesta, reverse(f"{proveedor}_login"))

    def test_boton_redirige_al_proveedor(self):
        """El botón manda a GitHub con el client_id y la URL de retorno; el secreto nunca viaja."""
        SocialApp.objects.create(
            provider="github",
            name="GitHub",
            client_id="id-de-prueba",
            secret="secreto-de-prueba",
        )
        respuesta = self.client.post(reverse("github_login"))
        self.assertEqual(respuesta.status_code, 302)
        destino = respuesta["Location"]
        self.assertTrue(destino.startswith("https://github.com/login/oauth/authorize"))
        self.assertIn("client_id=id-de-prueba", destino)
        self.assertIn("github%2Flogin%2Fcallback", destino)
        self.assertNotIn("secreto-de-prueba", destino)

    def test_cuentas_conectadas(self):
        usuario = get_user_model().objects.create_user(
            "ana", "ana@ejemplo.mx", "Clave-segura-2026"
        )
        self.client.force_login(usuario)
        respuesta = self.client.get(reverse("inicio"))
        self.assertContains(respuesta, reverse("socialaccount_connections"))
        self.assertEqual(
            self.client.get(reverse("socialaccount_connections")).status_code, 200
        )


class PruebasSalida(TestCase):
    """Cerrar sesión pide confirmación y solo sale por POST."""

    def setUp(self):
        self.usuario = get_user_model().objects.create_user(
            "beto", "beto@ejemplo.mx", "Clave-segura-2026"
        )
        self.client.force_login(self.usuario)

    def test_pagina_de_confirmacion(self):
        respuesta = self.client.get(reverse("account_logout"))
        self.assertContains(respuesta, "Sí, cerrar sesión")
        self.assertContains(respuesta, "Cancelar")
        self.assertIn("_auth_user_id", self.client.session)

    def test_salir_por_post(self):
        respuesta = self.client.post(reverse("account_logout"))
        self.assertEqual(respuesta.status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)


class PruebasConfiguracionDeCorreo(TestCase):
    def test_variables_vacias_usan_los_valores_de_desarrollo(self):
        """Con EMAIL_BACKEND= vacío (como en .env.ejemplo) el correo no debe romperse."""
        import importlib
        from unittest.mock import patch as parchar

        import config.settings as ajustes

        with parchar.dict(
            "os.environ", {"EMAIL_BACKEND": "", "DEFAULT_FROM_EMAIL": ""}
        ):
            recargados = importlib.reload(ajustes)
            self.assertEqual(
                recargados.EMAIL_BACKEND,
                "django.core.mail.backends.console.EmailBackend",
            )
            self.assertEqual(
                recargados.DEFAULT_FROM_EMAIL, "Volante <no-responder@localhost>"
            )
        importlib.reload(ajustes)


class PruebasNombreVisible(TestCase):
    def setUp(self):
        cache.clear()

    def test_registro_guarda_nombre_y_apellidos(self):
        self.client.post(
            reverse("account_signup"),
            {
                "first_name": " Lucía ",
                "last_name": "Ramírez",
                "email": "lucia@ejemplo.mx",
                "password1": "Clave-segura-2026",
                "password2": "Clave-segura-2026",
            },
        )
        usuario = get_user_model().objects.get(email="lucia@ejemplo.mx")
        self.assertEqual(usuario.nombre_visible, "Lucía Ramírez")
        self.assertEqual(str(usuario), "Lucía Ramírez")

    def test_registro_sin_nombre_se_rechaza(self):
        respuesta = self.client.post(
            reverse("account_signup"),
            {
                "email": "x@ejemplo.mx",
                "password1": "Clave-segura-2026",
                "password2": "Clave-segura-2026",
            },
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(get_user_model().objects.filter(email="x@ejemplo.mx").exists())

    def test_sin_nombre_se_ve_el_usuario_nunca_el_correo(self):
        usuario = get_user_model().objects.create_user(
            username="luis.m", email="luis@ejemplo.mx"
        )
        self.assertEqual(usuario.nombre_visible, "luis.m")

    def test_mi_perfil(self):
        usuario = get_user_model().objects.create_user(
            username="ana", email="ana@ejemplo.mx", password="Clave-segura-2026"
        )
        self.assertRedirects(
            self.client.get(reverse("perfil")),
            f"{reverse('account_login')}?next={reverse('perfil')}",
        )
        self.client.force_login(usuario)
        self.assertContains(self.client.get(reverse("perfil")), "Mi perfil")
        self.assertContains(self.client.get(reverse("inicio")), reverse("perfil"))
        # Sin nombre, cada página le recuerda ponerlo (menos Mi perfil).
        self.assertContains(self.client.get(reverse("inicio")), "Agrega tu nombre")
        self.assertNotContains(self.client.get(reverse("perfil")), "Agrega tu nombre")
        respuesta = self.client.post(
            reverse("perfil"), {"first_name": "Ana", "last_name": ""}
        )
        self.assertEqual(respuesta.status_code, 200)  # los dos son obligatorios
        self.client.post(reverse("perfil"), {"first_name": "Ana", "last_name": "López"})
        usuario.refresh_from_db()
        self.assertEqual(usuario.nombre_visible, "Ana López")
        self.assertContains(self.client.get(reverse("inicio")), "Ana López")
        self.assertNotContains(self.client.get(reverse("inicio")), "Agrega tu nombre")
