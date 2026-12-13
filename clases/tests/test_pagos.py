import hashlib
import hmac
import json
import time
from decimal import Decimal
from unittest.mock import patch

import stripe
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from escuelas.fabricas import agregar_miembro, crear_escuela
from escuelas.models import Rol

from .. import reglas
from ..models import Compra, Paquete
from .test_paquetes_vehiculos import crear_paquete

SECRETO = "whsec_prueba"


def firmar(cuerpo, secreto=SECRETO):
    marca = int(time.time())
    firma = hmac.new(
        secreto.encode(), f"{marca}.{cuerpo}".encode(), hashlib.sha256
    ).hexdigest()
    return f"t={marca},v1={firma}"


def evento(tipo, sesion_id="cs_test_1", pagada=True):
    return json.dumps(
        {
            "id": f"evt_{tipo}",
            "object": "event",
            "type": tipo,
            "data": {
                "object": {
                    "object": "checkout.session",
                    "id": sesion_id,
                    "payment_status": "paid" if pagada else "unpaid",
                }
            },
        }
    )


@override_settings(STRIPE_SECRET_KEY="sk_test_prueba", STRIPE_WEBHOOK_SECRET=SECRETO)
class BasePagos(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.escuela = crear_escuela("Autoescuela Centro")
        cls.direccion = cls.escuela.dueno
        cls.recepcion = agregar_miembro(cls.escuela, "recepcion", Rol.RECEPCION)
        cls.instructor = agregar_miembro(cls.escuela, "instructor", Rol.INSTRUCTOR)
        cls.alumno = agregar_miembro(cls.escuela, "alumno", Rol.ALUMNO)
        cls.alumno2 = agregar_miembro(cls.escuela, "alumno2", Rol.ALUMNO)
        cls.paquete = crear_paquete(
            cls.escuela,
            "Completo",
            Paquete.Tipo.MIXTO,
            teoricas=5,
            practicas=10,
            precio="3499.50",
        )
        cls.otra = crear_escuela("Autoescuela Norte")
        cls.ajeno = agregar_miembro(cls.otra, "ajeno", Rol.ALUMNO)

    def url(self, nombre, *args):
        return reverse(nombre, args=[self.escuela.slug, *args])

    def compra(self, alumno=None, sesion="cs_test_1", estado=Compra.Estado.PENDIENTE):
        return Compra.objects.create(
            escuela=self.escuela,
            alumno=alumno or self.alumno,
            paquete=self.paquete,
            tipo_vehiculo="estandar",
            precio=self.paquete.precio,
            clases_teoricas=5,
            clases_practicas=10,
            sesion_stripe=sesion,
            estado=estado,
        )

    def webhook(self, cuerpo, firma=None):
        return self.client.post(
            reverse("webhook_stripe"),
            cuerpo,
            content_type="application/json",
            headers={"Stripe-Signature": firma or firmar(cuerpo)},
        )


class PruebasComprar(BasePagos):
    @patch("clases.pagos.cliente_stripe")
    def test_comprar_crea_la_compra_y_va_a_stripe(self, cliente):
        crear = cliente.return_value.v1.checkout.sessions.create
        crear.return_value.id = "cs_test_nueva"
        crear.return_value.url = "https://checkout.stripe.com/c/pay/cs_test_nueva"
        self.client.force_login(self.alumno)
        respuesta = self.client.post(
            self.url("comprar_paquete", self.paquete.pk),
            # Un precio enviado a mano se ignora: el monto sale del paquete.
            {"tipo_vehiculo": "automatico", "precio": "1.00", "unit_amount": "100"},
        )
        self.assertRedirects(
            respuesta,
            "https://checkout.stripe.com/c/pay/cs_test_nueva",
            fetch_redirect_response=False,
        )
        compra = Compra.objects.get()
        self.assertEqual(
            (
                compra.estado,
                compra.precio,
                compra.tipo_vehiculo,
                compra.clases_practicas,
                compra.sesion_stripe,
            ),
            (
                Compra.Estado.PENDIENTE,
                Decimal("3499.50"),
                "automatico",
                10,
                "cs_test_nueva",
            ),
        )
        parametros = crear.call_args.kwargs["params"]
        self.assertEqual(
            parametros["line_items"][0]["price_data"]["unit_amount"], 349950
        )
        self.assertEqual(parametros["line_items"][0]["price_data"]["currency"], "mxn")
        self.assertEqual(parametros["allowed_payment_method_types"], ["card", "oxxo"])
        self.assertNotIn("payment_method_types", parametros)  # la API actual lo rechaza
        self.assertEqual(parametros["client_reference_id"], str(compra.pk))
        # Una compra pendiente no da clases.
        self.assertEqual(reglas.saldo(self.alumno, self.escuela), {})

    @patch("clases.pagos.cliente_stripe")
    def test_paquete_con_practicas_exige_transmision(self, cliente):
        self.client.force_login(self.alumno)
        for tipo in ["", "manual"]:
            respuesta = self.client.post(
                self.url("comprar_paquete", self.paquete.pk),
                {"tipo_vehiculo": tipo},
                follow=True,
            )
            self.assertContains(respuesta, "Elige si tus clases prácticas")
        self.assertFalse(Compra.objects.exists())
        cliente.assert_not_called()

    @patch("clases.pagos.cliente_stripe")
    def test_paquete_teorico_no_pide_transmision(self, cliente):
        teorico = crear_paquete(
            self.escuela,
            "Teoría",
            Paquete.Tipo.TEORICO,
            teoricas=8,
            practicas=0,
            precio="900",
        )
        sesion = cliente.return_value.v1.checkout.sessions.create.return_value
        sesion.id, sesion.url = "cs_test_teoria", "https://checkout.stripe.com/x"
        self.client.force_login(self.alumno)
        self.client.post(
            self.url("comprar_paquete", teorico.pk), {"tipo_vehiculo": "estandar"}
        )
        self.assertEqual(Compra.objects.get().tipo_vehiculo, "")

    @patch("clases.pagos.cliente_stripe")
    def test_solo_alumnos_compran_y_solo_paquetes_activos_de_su_escuela(self, cliente):
        for usuario, codigo in [
            (self.direccion, 403),
            (self.recepcion, 403),
            (self.instructor, 403),
            (self.ajeno, 404),
        ]:
            self.client.force_login(usuario)
            with self.subTest(usuario=usuario.username):
                respuesta = self.client.post(
                    self.url("comprar_paquete", self.paquete.pk),
                    {"tipo_vehiculo": "estandar"},
                )
                self.assertEqual(respuesta.status_code, codigo)
        inactivo = crear_paquete(self.escuela, "Viejo", activo=False)
        ajeno = crear_paquete(self.otra, "De otra")
        self.client.force_login(self.alumno)
        for paquete in [inactivo, ajeno]:
            respuesta = self.client.post(
                self.url("comprar_paquete", paquete.pk), {"tipo_vehiculo": "estandar"}
            )
            self.assertEqual(respuesta.status_code, 404)
        self.client.logout()
        self.assertEqual(
            self.client.post(self.url("comprar_paquete", self.paquete.pk)).status_code,
            302,
        )
        self.assertFalse(Compra.objects.exists())
        cliente.assert_not_called()

    @patch("clases.pagos.cliente_stripe")
    def test_si_stripe_falla_se_avisa_y_no_queda_pendiente(self, cliente):
        cliente.return_value.v1.checkout.sessions.create.side_effect = (
            stripe.APIConnectionError("sin red")
        )
        self.client.force_login(self.alumno)
        respuesta = self.client.post(
            self.url("comprar_paquete", self.paquete.pk),
            {"tipo_vehiculo": "estandar"},
            follow=True,
        )
        self.assertContains(respuesta, "No pudimos conectar con el servicio de pagos")
        self.assertEqual(Compra.objects.get().estado, Compra.Estado.CANCELADA)

    def test_comprar_no_acepta_get(self):
        self.client.force_login(self.alumno)
        self.assertEqual(
            self.client.get(self.url("comprar_paquete", self.paquete.pk)).status_code,
            405,
        )


class PruebasWebhook(BasePagos):
    def test_pago_con_tarjeta_marca_pagada_y_avisa(self):
        compra = self.compra()
        respuesta = self.webhook(evento("checkout.session.completed"))
        self.assertEqual(respuesta.status_code, 200)
        compra.refresh_from_db()
        self.assertEqual(
            (compra.estado, compra.metodo),
            (Compra.Estado.PAGADA, Compra.Metodo.TARJETA),
        )
        self.assertIsNotNone(compra.pagada)
        self.assertEqual(reglas.disponibles(self.alumno, self.escuela, "estandar"), 10)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Pago confirmado", mail.outbox[0].subject)
        self.assertIn("$3,499.50", mail.outbox[0].body)
        self.assertEqual(mail.outbox[0].alternatives[0].mimetype, "text/html")

    def test_evento_repetido_no_duplica_nada(self):
        compra = self.compra()
        cuerpo = evento("checkout.session.completed")
        self.webhook(cuerpo)
        compra.refresh_from_db()
        primera = compra.pagada
        respuesta = self.webhook(cuerpo)
        self.assertEqual(respuesta.status_code, 200)
        compra.refresh_from_db()
        self.assertEqual(compra.pagada, primera)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(reglas.disponibles(self.alumno, self.escuela, "estandar"), 10)

    def test_firma_falsa_o_sin_firma(self):
        compra = self.compra()
        cuerpo = evento("checkout.session.completed")
        self.assertEqual(
            self.webhook(cuerpo, firmar(cuerpo, "whsec_otro")).status_code, 400
        )
        respuesta = self.client.post(
            reverse("webhook_stripe"), cuerpo, content_type="application/json"
        )
        self.assertEqual(respuesta.status_code, 400)
        compra.refresh_from_db()
        self.assertEqual(compra.estado, Compra.Estado.PENDIENTE)

    def test_cuerpo_alterado_despues_de_firmar(self):
        self.compra()
        cuerpo = evento("checkout.session.completed", sesion_id="cs_test_otro")
        firma = firmar(cuerpo)
        alterado = cuerpo.replace("cs_test_otro", "cs_test_1")
        self.assertEqual(self.webhook(alterado, firma).status_code, 400)
        self.assertEqual(Compra.objects.get().estado, Compra.Estado.PENDIENTE)

    def test_webhook_solo_post(self):
        self.assertEqual(self.client.get(reverse("webhook_stripe")).status_code, 405)

    def test_oxxo_queda_pendiente_hasta_que_se_paga(self):
        compra = self.compra()
        self.webhook(evento("checkout.session.completed", pagada=False))
        compra.refresh_from_db()
        self.assertEqual(
            (compra.estado, compra.metodo),
            (Compra.Estado.PENDIENTE, Compra.Metodo.OXXO),
        )
        self.assertEqual(reglas.saldo(self.alumno, self.escuela), {})
        self.assertEqual(len(mail.outbox), 0)
        self.webhook(evento("checkout.session.async_payment_succeeded"))
        compra.refresh_from_db()
        self.assertEqual(
            (compra.estado, compra.metodo), (Compra.Estado.PAGADA, Compra.Metodo.OXXO)
        )
        self.assertIn("en OXXO", mail.outbox[0].body)

    def test_oxxo_vencido_o_fallido_se_cancela(self):
        for tipo, sesion in [
            ("checkout.session.async_payment_failed", "cs_a"),
            ("checkout.session.expired", "cs_b"),
        ]:
            compra = self.compra(sesion=sesion)
            self.webhook(evento(tipo, sesion_id=sesion))
            compra.refresh_from_db()
            self.assertEqual(compra.estado, Compra.Estado.CANCELADA)

    def test_un_aviso_tardio_no_cancela_una_compra_pagada(self):
        compra = self.compra(estado=Compra.Estado.PAGADA)
        self.webhook(evento("checkout.session.expired"))
        compra.refresh_from_db()
        self.assertEqual(compra.estado, Compra.Estado.PAGADA)

    def test_evento_desconocido_se_ignora(self):
        self.compra()
        self.assertEqual(
            self.webhook(evento("payment_intent.created")).status_code, 200
        )
        self.assertEqual(Compra.objects.get().estado, Compra.Estado.PENDIENTE)


class PruebasVistasCompras(BasePagos):
    def test_compras_por_rol(self):
        mia = self.compra()
        de_otro = self.compra(alumno=self.alumno2, sesion="cs_2")
        self.client.force_login(self.alumno)
        respuesta = self.client.get(self.url("compras"))
        self.assertContains(respuesta, self.url("detalle_compra", mia.pk))
        self.assertNotContains(respuesta, self.url("detalle_compra", de_otro.pk))
        self.assertEqual(
            self.client.get(self.url("detalle_compra", de_otro.pk)).status_code, 404
        )
        for usuario, codigo in [
            (self.recepcion, 200),
            (self.direccion, 200),
            (self.instructor, 403),
            (self.ajeno, 404),
        ]:
            self.client.force_login(usuario)
            with self.subTest(usuario=usuario.username):
                self.assertEqual(
                    self.client.get(self.url("compras")).status_code, codigo
                )
                self.assertEqual(
                    self.client.get(self.url("detalle_compra", de_otro.pk)).status_code,
                    codigo,
                )

    def test_regreso_sin_pagar_muestra_mensaje_claro(self):
        compra = self.compra()
        self.client.force_login(self.alumno)
        respuesta = self.client.get(
            self.url("detalle_compra", compra.pk) + "?cancelado=1"
        )
        self.assertContains(respuesta, "No se completó el pago y no se te cobró nada")

    def test_oxxo_pendiente_explica_que_falta_pagar(self):
        compra = self.compra()
        Compra.objects.filter(pk=compra.pk).update(metodo=Compra.Metodo.OXXO)
        self.client.force_login(self.alumno)
        respuesta = self.client.get(
            self.url("detalle_compra", compra.pk) + "?session_id=cs_test_1"
        )
        self.assertContains(respuesta, "Pendiente de pago en OXXO")
        self.assertContains(respuesta, "Paga en cualquier OXXO")

    def test_lista_sin_n_mas_1(self):
        for numero in range(6):
            self.compra(
                alumno=self.alumno2 if numero % 2 else self.alumno,
                sesion=f"cs_{numero}",
            )
        self.client.force_login(self.recepcion)
        self.client.get(self.url("compras"))
        with self.assertNumQueries(8):
            self.client.get(self.url("compras"))
