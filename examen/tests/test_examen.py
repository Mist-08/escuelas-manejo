from collections import Counter
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from escuelas.fabricas import agregar_miembro, crear_escuela
from escuelas.models import Rol

from ..models import (
    MINUTOS_POR_INTENTO,
    PREGUNTAS_POR_TEMA,
    TOLERANCIA,
    Intento,
    Opcion,
    Pregunta,
    Tema,
)
from ..reglas import (
    ExamenNoDisponible,
    aprobo_examen,
    entregar_intento,
    iniciar_intento,
)


def respuestas_de(intento, correctas=None):
    """Arma el POST del intento: las primeras `correctas` bien y el resto mal."""
    datos = {}
    respuestas = list(intento.respuestas.select_related("pregunta"))
    correctas = len(respuestas) if correctas is None else correctas
    for numero, respuesta in enumerate(respuestas):
        opcion = Opcion.objects.filter(
            pregunta=respuesta.pregunta, correcta=numero < correctas
        ).first()
        datos[f"pregunta_{respuesta.pregunta_id}"] = str(opcion.pk)
    return datos


class BaseExamen(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.escuela = crear_escuela("Autoescuela Centro")
        cls.direccion = cls.escuela.dueno
        cls.recepcion = agregar_miembro(cls.escuela, "recepcion", Rol.RECEPCION)
        cls.instructor = agregar_miembro(cls.escuela, "instructor", Rol.INSTRUCTOR)
        cls.alumno = agregar_miembro(cls.escuela, "alumno", Rol.ALUMNO)
        cls.otro_alumno = agregar_miembro(cls.escuela, "otro", Rol.ALUMNO)
        call_command("cargar_banco_preguntas", cls.escuela.slug, stdout=StringIO())
        cls.otra = crear_escuela("Autoescuela Norte")
        cls.ajeno = agregar_miembro(cls.otra, "ajeno", Rol.ALUMNO)

    def url(self, nombre, *args):
        return reverse(nombre, args=[self.escuela.slug, *args])

    def presentar(self, alumno, correctas=None, ahora=None):
        intento = iniciar_intento(alumno, self.escuela, ahora=ahora)
        datos = {
            k.removeprefix("pregunta_"): v
            for k, v in respuestas_de(intento, correctas).items()
        }
        return entregar_intento(intento.pk, datos, ahora=ahora)[0]


class PruebasPreguntasAlAzar(BaseExamen):
    def test_preguntas_por_tema(self):
        intento = iniciar_intento(self.alumno, self.escuela)
        temas = Counter(intento.preguntas.values_list("tema__nombre", flat=True))
        self.assertEqual(len(temas), 4)
        self.assertTrue(
            all(cuantas == PREGUNTAS_POR_TEMA for cuantas in temas.values())
        )
        self.assertEqual(intento.respuestas.count(), 4 * PREGUNTAS_POR_TEMA)
        self.assertEqual(
            intento.limite - intento.inicio, timedelta(minutes=MINUTOS_POR_INTENTO)
        )

    def test_no_siempre_salen_las_mismas(self):
        juegos = set()
        for alumno_numero in range(6):
            alumno = agregar_miembro(self.escuela, f"azar{alumno_numero}", Rol.ALUMNO)
            juegos.add(
                frozenset(
                    iniciar_intento(alumno, self.escuela).preguntas.values_list(
                        "pk", flat=True
                    )
                )
            )
        self.assertGreater(len(juegos), 1)

    def test_no_usa_preguntas_inactivas_ni_de_otra_escuela(self):
        Pregunta.objects.filter(tema__nombre="Reglamento").update(activa=False)
        call_command("cargar_banco_preguntas", self.otra.slug, stdout=StringIO())
        intento = iniciar_intento(self.alumno, self.escuela)
        self.assertFalse(intento.preguntas.filter(activa=False).exists())
        self.assertFalse(intento.preguntas.exclude(escuela=self.escuela).exists())

    def test_tema_con_menos_preguntas_las_usa_todas(self):
        tema = Tema.objects.create(escuela=self.escuela, nombre="Mecánica")
        pregunta = Pregunta.objects.create(
            escuela=self.escuela, tema=tema, texto="¿Qué mide el tacómetro?"
        )
        Opcion.objects.create(pregunta=pregunta, texto="Revoluciones", correcta=True)
        Opcion.objects.create(pregunta=pregunta, texto="Velocidad")
        intento = iniciar_intento(self.alumno, self.escuela)
        self.assertIn(pregunta, intento.preguntas.all())

    def test_sin_preguntas_no_hay_examen(self):
        alumno = agregar_miembro(self.otra, "nuevo", Rol.ALUMNO)
        with self.assertRaisesMessage(ExamenNoDisponible, "todavía no tiene preguntas"):
            iniciar_intento(alumno, self.otra)


class PruebasCalificacion(BaseExamen):
    def test_todo_bien_aprueba(self):
        intento = self.presentar(self.alumno)
        self.assertEqual(intento.calificacion, 100)
        self.assertTrue(intento.aprobado)
        self.assertTrue(aprobo_examen(self.alumno, self.escuela))
        self.assertFalse(aprobo_examen(self.alumno, self.otra))

    def test_limite_exacto_de_80(self):
        # 12 preguntas: 10 bien = 83.33 aprueba; 9 bien = 75 no.
        self.assertFalse(self.presentar(self.alumno, correctas=9).aprobado)
        self.assertTrue(self.presentar(self.otro_alumno, correctas=10).aprobado)

    def test_opcion_de_otra_pregunta_no_cuenta(self):
        intento = iniciar_intento(self.alumno, self.escuela)
        ajena = (
            Opcion.objects.filter(correcta=True)
            .exclude(pregunta__in=intento.preguntas.all())
            .first()
        )
        datos = {
            str(p): str(ajena.pk)
            for p in intento.preguntas.values_list("pk", flat=True)
        }
        intento, _ = entregar_intento(intento.pk, datos)
        self.assertEqual(intento.aciertos, 0)
        self.assertFalse(intento.respuestas.exclude(opcion=None).exists())

    def test_datos_invalidos_no_rompen(self):
        intento = iniciar_intento(self.alumno, self.escuela)
        intento, _ = entregar_intento(intento.pk, {"no-existe": "x", "otra": None})
        self.assertEqual(intento.calificacion, 0)


class PruebasTiempoLimite(BaseExamen):
    def test_entrega_justo_en_el_limite_cuenta(self):
        intento = iniciar_intento(self.alumno, self.escuela)
        datos = {
            k.removeprefix("pregunta_"): v for k, v in respuestas_de(intento).items()
        }
        intento, a_tiempo = entregar_intento(
            intento.pk, datos, ahora=intento.limite + TOLERANCIA
        )
        self.assertTrue(a_tiempo)
        self.assertTrue(intento.aprobado)

    def test_entrega_un_segundo_tarde_no_cuenta(self):
        intento = iniciar_intento(self.alumno, self.escuela)
        datos = {
            k.removeprefix("pregunta_"): v for k, v in respuestas_de(intento).items()
        }
        tarde = intento.limite + TOLERANCIA + timedelta(seconds=1)
        intento, a_tiempo = entregar_intento(intento.pk, datos, ahora=tarde)
        self.assertFalse(a_tiempo)
        self.assertEqual(intento.calificacion, 0)
        self.assertFalse(intento.aprobado)

    def test_intento_abandonado_cuenta_como_usado(self):
        intento = iniciar_intento(self.alumno, self.escuela)
        Intento.objects.filter(pk=intento.pk).update(
            inicio=timezone.now() - timedelta(hours=25),
            limite=timezone.now() - timedelta(hours=24),
        )
        intento.refresh_from_db()
        self.assertFalse(intento.en_curso)
        self.assertTrue(intento.vencido_sin_entregar)
        segundo = iniciar_intento(self.alumno, self.escuela)
        self.assertEqual(segundo.numero, 2)

    def test_iniciar_dos_veces_continua_el_mismo(self):
        primero = iniciar_intento(self.alumno, self.escuela)
        self.assertEqual(iniciar_intento(self.alumno, self.escuela), primero)
        self.assertEqual(Intento.objects.count(), 1)

    def test_doble_entrega_no_recalifica(self):
        intento = iniciar_intento(self.alumno, self.escuela)
        datos = {
            k.removeprefix("pregunta_"): v for k, v in respuestas_de(intento, 0).items()
        }
        entregar_intento(intento.pk, datos)
        with self.assertRaisesMessage(ExamenNoDisponible, "ya se había entregado"):
            entregar_intento(
                intento.pk,
                {
                    k.removeprefix("pregunta_"): v
                    for k, v in respuestas_de(intento).items()
                },
            )
        intento.refresh_from_db()
        self.assertEqual(intento.calificacion, 0)


class PruebasIntentos(BaseExamen):
    def test_veinticuatro_horas_entre_intentos(self):
        inicio = timezone.now() - timedelta(days=3)
        self.presentar(self.alumno, correctas=0, ahora=inicio)
        casi = inicio + timedelta(hours=24) - timedelta(seconds=1)
        with self.assertRaisesMessage(ExamenNoDisponible, "Debes esperar 24 horas"):
            iniciar_intento(self.alumno, self.escuela, ahora=casi)
        segundo = iniciar_intento(
            self.alumno, self.escuela, ahora=inicio + timedelta(hours=24)
        )
        self.assertEqual(segundo.numero, 2)

    def test_maximo_tres_intentos(self):
        inicio = timezone.now() - timedelta(days=5)
        for dia in range(3):
            self.presentar(self.alumno, correctas=0, ahora=inicio + timedelta(days=dia))
        with self.assertRaisesMessage(ExamenNoDisponible, "Ya usaste tus 3 intentos"):
            iniciar_intento(self.alumno, self.escuela)

    def test_aprobado_ya_no_presenta(self):
        self.presentar(self.alumno, ahora=timezone.now() - timedelta(days=2))
        with self.assertRaisesMessage(ExamenNoDisponible, "Ya aprobaste"):
            iniciar_intento(self.alumno, self.escuela)

    def test_la_base_de_datos_impide_un_cuarto_intento(self):
        with self.assertRaises(IntegrityError):
            Intento.objects.create(escuela=self.escuela, alumno=self.alumno, numero=4)

    def test_la_base_de_datos_impide_repetir_numero(self):
        Intento.objects.create(escuela=self.escuela, alumno=self.alumno, numero=1)
        with self.assertRaises(IntegrityError):
            Intento.objects.create(escuela=self.escuela, alumno=self.alumno, numero=1)

    def test_los_intentos_son_por_escuela(self):
        from escuelas.models import Membresia

        Membresia.objects.create(usuario=self.alumno, escuela=self.otra, rol=Rol.ALUMNO)
        call_command("cargar_banco_preguntas", self.otra.slug, stdout=StringIO())
        self.presentar(self.alumno, correctas=0)
        self.assertEqual(iniciar_intento(self.alumno, self.otra).numero, 1)


class PruebasVistasExamen(BaseExamen):
    def test_pagina_del_examen_por_rol(self):
        for usuario, codigo in [
            (self.direccion, 200),
            (self.recepcion, 200),
            (self.instructor, 200),
            (self.alumno, 200),
            (self.ajeno, 404),
        ]:
            self.client.force_login(usuario)
            with self.subTest(usuario=usuario.username):
                self.assertEqual(
                    self.client.get(self.url("examen")).status_code, codigo
                )
        self.client.logout()
        self.assertEqual(self.client.get(self.url("examen")).status_code, 302)

    def test_solo_alumnos_inician(self):
        for usuario in [self.direccion, self.recepcion, self.instructor]:
            self.client.force_login(usuario)
            self.assertEqual(
                self.client.post(self.url("iniciar_intento")).status_code, 403
            )
        self.assertFalse(Intento.objects.exists())

    def test_flujo_completo_del_alumno(self):
        self.client.force_login(self.alumno)
        self.assertContains(
            self.client.get(self.url("examen")), "Empezar intento 1 de 3"
        )
        respuesta = self.client.post(self.url("iniciar_intento"))
        intento = Intento.objects.get()
        self.assertRedirects(respuesta, self.url("intento", intento.pk))
        pagina = self.client.get(self.url("intento", intento.pk))
        self.assertContains(pagina, "Entregar examen")
        respuesta = self.client.post(
            self.url("intento", intento.pk), respuestas_de(intento), follow=True
        )
        self.assertContains(respuesta, "Aprobaste")
        self.assertContains(
            self.client.get(self.url("examen")), "Ya aprobaste el examen teórico"
        )

    def test_intento_de_otro_alumno_404(self):
        intento = iniciar_intento(self.alumno, self.escuela)
        self.client.force_login(self.otro_alumno)
        self.assertEqual(
            self.client.get(self.url("intento", intento.pk)).status_code, 404
        )
        self.assertEqual(
            self.client.post(
                self.url("intento", intento.pk), respuestas_de(intento)
            ).status_code,
            404,
        )
        intento.refresh_from_db()
        self.assertIsNone(intento.entregado)

    def test_intento_desde_otra_escuela_404(self):
        intento = iniciar_intento(self.alumno, self.escuela)
        from escuelas.models import Membresia

        Membresia.objects.create(usuario=self.alumno, escuela=self.otra, rol=Rol.ALUMNO)
        self.client.force_login(self.alumno)
        url = reverse("intento", args=[self.otra.slug, intento.pk])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_entrega_tarde_por_la_vista(self):
        self.client.force_login(self.alumno)
        self.client.post(self.url("iniciar_intento"))
        intento = Intento.objects.get()
        datos = respuestas_de(intento)
        with patch(
            "django.utils.timezone.now",
            return_value=intento.limite + timedelta(minutes=5),
        ):
            respuesta = self.client.post(
                self.url("intento", intento.pk), datos, follow=True
            )
        self.assertContains(respuesta, "Se acabó el tiempo")
        intento.refresh_from_db()
        self.assertFalse(intento.aprobado)

    def test_resultados_del_personal_sin_n_mas_1(self):
        for numero in range(5):
            alumno = agregar_miembro(self.escuela, f"res{numero}", Rol.ALUMNO)
            self.presentar(alumno, correctas=numero)
        self.client.force_login(self.recepcion)
        respuesta = self.client.get(self.url("examen"))
        self.assertContains(respuesta, "Res4 Prueba")
        with self.assertNumQueries(7):
            self.client.get(self.url("examen"))


class PruebasBancoDePreguntas(BaseExamen):
    def test_banco_solo_direccion_e_instructores(self):
        for usuario, codigo in [
            (self.direccion, 200),
            (self.instructor, 200),
            (self.recepcion, 403),
            (self.alumno, 403),
            (self.ajeno, 404),
        ]:
            self.client.force_login(usuario)
            with self.subTest(usuario=usuario.username):
                self.assertEqual(
                    self.client.get(self.url("preguntas")).status_code, codigo
                )
                self.assertEqual(
                    self.client.get(self.url("nueva_pregunta")).status_code, codigo
                )

    def test_banco_sin_n_mas_1(self):
        self.client.force_login(self.instructor)
        self.client.get(self.url("preguntas"))
        # sesión, usuario, escuela, membresía, 2 de permisos, preguntas, opciones y temas
        with self.assertNumQueries(9):
            self.client.get(self.url("preguntas"))

    def datos(self, correctas=(1,), textos=("Rojo", "Verde", "Ámbar", "")):
        datos = {
            "tema": Tema.objects.get(escuela=self.escuela, nombre="Reglamento").pk,
            "texto": "¿Pregunta nueva?",
            "activa": "on",
            "opciones-TOTAL_FORMS": "4",
            "opciones-INITIAL_FORMS": "0",
            "opciones-MIN_NUM_FORMS": "0",
            "opciones-MAX_NUM_FORMS": "6",
        }
        for numero, texto in enumerate(textos):
            datos[f"opciones-{numero}-texto"] = texto
            if numero in correctas:
                datos[f"opciones-{numero}-correcta"] = "on"
        return datos

    def test_crear_pregunta_con_una_correcta(self):
        self.client.force_login(self.instructor)
        respuesta = self.client.post(self.url("nueva_pregunta"), self.datos())
        self.assertRedirects(respuesta, self.url("preguntas"))
        pregunta = Pregunta.objects.get(texto="¿Pregunta nueva?")
        self.assertEqual(pregunta.opciones.count(), 3)
        self.assertEqual(pregunta.opciones.get(correcta=True).texto, "Verde")

    def test_exactamente_una_correcta(self):
        self.client.force_login(self.instructor)
        for correctas in [(), (0, 1)]:
            respuesta = self.client.post(
                self.url("nueva_pregunta"), self.datos(correctas=correctas)
            )
            self.assertContains(respuesta, "Marca exactamente una opción correcta")
        self.assertFalse(Pregunta.objects.filter(texto="¿Pregunta nueva?").exists())

    def test_cambiar_la_correcta_al_editar(self):
        self.client.force_login(self.direccion)
        self.client.post(self.url("nueva_pregunta"), self.datos())
        pregunta = Pregunta.objects.get(texto="¿Pregunta nueva?")
        opciones = list(pregunta.opciones.order_by("id"))
        datos = self.datos(correctas=(2,))
        datos["opciones-INITIAL_FORMS"] = "3"
        for numero, opcion in enumerate(opciones):
            datos[f"opciones-{numero}-id"] = opcion.pk
        respuesta = self.client.post(self.url("editar_pregunta", pregunta.pk), datos)
        self.assertRedirects(respuesta, self.url("preguntas"))
        self.assertEqual(pregunta.opciones.get(correcta=True).texto, "Ámbar")

    def test_no_usa_temas_de_otra_escuela(self):
        tema_ajeno = Tema.objects.create(escuela=self.otra, nombre="Ajeno")
        self.client.force_login(self.instructor)
        datos = self.datos()
        datos["tema"] = tema_ajeno.pk
        respuesta = self.client.post(self.url("nueva_pregunta"), datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Pregunta.objects.filter(texto="¿Pregunta nueva?").exists())

    def test_pregunta_de_otra_escuela_404(self):
        call_command("cargar_banco_preguntas", self.otra.slug, stdout=StringIO())
        ajena = Pregunta.objects.filter(escuela=self.otra).first()
        self.client.force_login(self.direccion)
        self.assertEqual(
            self.client.get(self.url("editar_pregunta", ajena.pk)).status_code, 404
        )

    def test_temas_sin_repetir(self):
        self.client.force_login(self.instructor)
        self.client.post(self.url("nuevo_tema"), {"nombre": "Mecánica"})
        respuesta = self.client.post(
            self.url("nuevo_tema"), {"nombre": "mecánica"}, follow=True
        )
        self.assertContains(respuesta, "Ese tema ya existe")
        self.assertEqual(
            Tema.objects.filter(
                escuela=self.escuela, nombre__iexact="mecánica"
            ).count(),
            1,
        )

    def test_la_base_de_datos_impide_dos_correctas(self):
        pregunta = Pregunta.objects.filter(escuela=self.escuela).first()
        with self.assertRaises(IntegrityError):
            Opcion.objects.create(
                pregunta=pregunta, texto="Otra correcta", correcta=True
            )
