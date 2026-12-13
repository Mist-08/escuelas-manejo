from datetime import datetime, time, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core import mail
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from escuelas.fabricas import agregar_miembro, crear_escuela
from escuelas.models import Rol
from examen.models import Intento

from .. import reglas
from ..models import Clase, Compra, HistorialClase, Paquete, TipoVehiculo, Vehiculo
from .test_paquetes_vehiculos import crear_paquete, crear_vehiculo

ESTANDAR, AUTOMATICO = TipoVehiculo.ESTANDAR, TipoVehiculo.AUTOMATICO


def a_las(dias, hora):
    """Fecha y hora local dentro de `dias` días."""
    fecha = timezone.localdate() + timedelta(days=dias)
    return datetime.combine(fecha, time(hora), tzinfo=timezone.get_current_timezone())


def aprobar_examen(alumno, escuela):
    Intento.objects.create(
        escuela=escuela, alumno=alumno, numero=1, aprobado=True, calificacion=100
    )


def comprar(alumno, escuela, tipo=ESTANDAR, practicas=10, estado=Compra.Estado.PAGADA):
    paquete = crear_paquete(
        escuela, nombre=f"Paquete {Compra.objects.count()}", practicas=practicas
    )
    return Compra.objects.create(
        escuela=escuela,
        alumno=alumno,
        paquete=paquete,
        tipo_vehiculo=tipo,
        precio=paquete.precio,
        clases_practicas=practicas,
        estado=estado,
    )


class BaseAgenda(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.escuela = crear_escuela("Autoescuela Centro")
        cls.direccion = cls.escuela.dueno
        cls.recepcion = agregar_miembro(cls.escuela, "recepcion", Rol.RECEPCION)
        cls.instructor = agregar_miembro(cls.escuela, "instructor", Rol.INSTRUCTOR)
        cls.instructor2 = agregar_miembro(cls.escuela, "instructor2", Rol.INSTRUCTOR)
        cls.alumno = agregar_miembro(cls.escuela, "alumno", Rol.ALUMNO)
        cls.alumno2 = agregar_miembro(cls.escuela, "alumno2", Rol.ALUMNO)
        cls.estandar = crear_vehiculo(cls.escuela, "EST-001", ESTANDAR)
        cls.automatico = crear_vehiculo(cls.escuela, "AUT-001", AUTOMATICO)
        for alumno in [cls.alumno, cls.alumno2]:
            aprobar_examen(alumno, cls.escuela)
            comprar(alumno, cls.escuela)
        cls.otra = crear_escuela("Autoescuela Norte")
        cls.ajeno = agregar_miembro(cls.otra, "ajeno", Rol.ALUMNO)

    def agendar(
        self, alumno=None, inicio=None, tipo=ESTANDAR, instructor=None, ahora=None
    ):
        alumno = alumno or self.alumno
        return reglas.agendar(
            self.escuela,
            alumno,
            tipo,
            inicio or a_las(3, 10),
            alumno,
            instructor=instructor,
            ahora=ahora,
        )

    def url(self, nombre, *args):
        return reverse(nombre, args=[self.escuela.slug, *args])


class PruebasReglaInstructorYVehiculo(BaseAgenda):
    def test_agendar_asigna_instructor_y_vehiculo_del_tipo(self):
        clase = self.agendar()
        self.assertEqual(clase.vehiculo, self.estandar)
        self.assertIn(clase.instructor, [self.instructor, self.instructor2])
        self.assertEqual(clase.estado, Clase.Estado.AGENDADA)
        cambio = clase.historial.get()
        self.assertEqual(
            (cambio.de_estado, cambio.a_estado, cambio.usuario),
            ("", "agendada", self.alumno),
        )

    def test_vehiculo_ocupado_a_la_misma_hora(self):
        self.agendar()
        with self.assertRaisesMessage(
            reglas.ReglaRota, "No hay vehículos estándars libres"
        ):
            self.agendar(alumno=self.alumno2)

    def test_horas_que_se_tocan_no_chocan(self):
        """10:00-11:00 y 11:00-12:00 usan el mismo vehículo sin problema."""
        self.agendar(inicio=a_las(3, 10))
        clase = self.agendar(alumno=self.alumno2, inicio=a_las(3, 11))
        self.assertEqual(clase.vehiculo, self.estandar)

    def test_instructor_ocupado(self):
        crear_vehiculo(self.escuela, "EST-002", ESTANDAR)
        self.agendar(instructor=self.instructor)
        with self.assertRaisesMessage(reglas.ReglaRota, "Ese instructor no está libre"):
            self.agendar(alumno=self.alumno2, instructor=self.instructor)
        clase = self.agendar(alumno=self.alumno2)
        self.assertEqual(clase.instructor, self.instructor2)

    def test_sin_instructores_libres(self):
        crear_vehiculo(self.escuela, "EST-002", ESTANDAR)
        crear_vehiculo(self.escuela, "EST-003", ESTANDAR)
        tercero = agregar_miembro(self.escuela, "alumno3", Rol.ALUMNO)
        aprobar_examen(tercero, self.escuela)
        comprar(tercero, self.escuela)
        self.agendar()
        self.agendar(alumno=self.alumno2)
        with self.assertRaisesMessage(reglas.ReglaRota, "No hay instructores libres"):
            self.agendar(alumno=tercero)

    def test_el_vehiculo_es_del_tipo_comprado(self):
        with self.assertRaisesMessage(
            reglas.ReglaRota, "No te quedan clases prácticas en vehículo automático"
        ):
            self.agendar(tipo=AUTOMATICO)
        comprar(self.alumno, self.escuela, tipo=AUTOMATICO, practicas=2)
        self.assertEqual(self.agendar(tipo=AUTOMATICO).vehiculo, self.automatico)

    def test_instructor_de_otra_escuela_no_sirve(self):
        de_otra = agregar_miembro(self.otra, "instr_norte", Rol.INSTRUCTOR)
        with self.assertRaisesMessage(reglas.ReglaRota, "Ese instructor no está libre"):
            self.agendar(instructor=de_otra)

    def test_la_base_de_datos_impide_dos_clases_del_vehiculo(self):
        self.agendar(instructor=self.instructor)
        with self.assertRaises(IntegrityError):
            Clase.objects.create(
                escuela=self.escuela,
                alumno=self.alumno2,
                instructor=self.instructor2,
                vehiculo=self.estandar,
                tipo_vehiculo=ESTANDAR,
                inicio=a_las(3, 10),
            )

    def test_la_base_de_datos_impide_dos_clases_del_instructor(self):
        self.agendar(instructor=self.instructor)
        otro = crear_vehiculo(self.escuela, "EST-002", ESTANDAR)
        with self.assertRaises(IntegrityError):
            Clase.objects.create(
                escuela=self.escuela,
                alumno=self.alumno2,
                instructor=self.instructor,
                vehiculo=otro,
                tipo_vehiculo=ESTANDAR,
                inicio=a_las(3, 10),
            )

    def test_horarios(self):
        for inicio, mensaje in [
            (a_las(3, 10) + timedelta(minutes=30), "en punto"),
            (a_las(3, 6), "Solo hay clases de 7:00 a 20:00"),
            (a_las(3, 20), "Solo hay clases de 7:00 a 20:00"),
            (a_las(-1, 10), "ya pasó"),
        ]:
            with self.subTest(inicio=inicio), self.assertRaisesMessage(
                reglas.ReglaRota, mensaje
            ):
                self.agendar(inicio=inicio)
        self.assertEqual(self.agendar(inicio=a_las(3, 7)).inicio, a_las(3, 7))
        self.assertEqual(self.agendar(inicio=a_las(4, 19)).inicio, a_las(4, 19))


class PruebasReglaExamenYSaldo(BaseAgenda):
    def test_sin_examen_aprobado_no_hay_practicas(self):
        nuevo = agregar_miembro(self.escuela, "nuevo", Rol.ALUMNO)
        comprar(nuevo, self.escuela)
        with self.assertRaisesMessage(reglas.ReglaRota, "aprobar el examen teórico"):
            self.agendar(alumno=nuevo)
        Intento.objects.create(
            escuela=self.escuela,
            alumno=nuevo,
            numero=1,
            aprobado=False,
            calificacion=60,
        )
        with self.assertRaisesMessage(reglas.ReglaRota, "aprobar el examen teórico"):
            self.agendar(alumno=nuevo)

    def test_examen_de_otra_escuela_no_cuenta(self):
        from escuelas.models import Membresia

        Membresia.objects.create(usuario=self.alumno, escuela=self.otra, rol=Rol.ALUMNO)
        crear_vehiculo(self.otra, "NOR-001", ESTANDAR)
        agregar_miembro(self.otra, "instr_norte", Rol.INSTRUCTOR)
        comprar(self.alumno, self.otra)
        with self.assertRaisesMessage(reglas.ReglaRota, "aprobar el examen teórico"):
            reglas.agendar(self.otra, self.alumno, ESTANDAR, a_las(3, 10), self.alumno)

    def test_saldo_compradas_menos_consumidas(self):
        comprar(self.alumno, self.escuela, practicas=5, estado=Compra.Estado.PENDIENTE)
        comprar(self.alumno, self.escuela, practicas=3, estado=Compra.Estado.CANCELADA)
        self.agendar(inicio=a_las(3, 10))
        self.assertEqual(
            reglas.saldo(self.alumno, self.escuela),
            {ESTANDAR: {"compradas": 10, "consumidas": 1, "disponibles": 9}},
        )

    def test_se_acaba_el_saldo_exacto(self):
        nuevo = agregar_miembro(self.escuela, "justo", Rol.ALUMNO)
        aprobar_examen(nuevo, self.escuela)
        comprar(nuevo, self.escuela, practicas=2)
        self.agendar(alumno=nuevo, inicio=a_las(3, 10))
        self.agendar(alumno=nuevo, inicio=a_las(4, 10))
        with self.assertRaisesMessage(
            reglas.ReglaRota, "No te quedan clases prácticas"
        ):
            self.agendar(alumno=nuevo, inicio=a_las(5, 10))

    def test_cancelada_a_tiempo_regresa_al_saldo_y_la_tardia_no(self):
        ahora = timezone.now()
        a_tiempo = self.agendar(inicio=a_las(5, 10))
        tarde = self.agendar(inicio=a_las(6, 10))
        reglas.cancelar(
            a_tiempo, self.alumno, self.alumno.membresias.get(), ahora=ahora
        )
        reglas.cancelar(
            tarde,
            self.alumno,
            self.alumno.membresias.get(),
            ahora=tarde.inicio - timedelta(hours=2),
        )
        self.assertEqual(reglas.disponibles(self.alumno, self.escuela, ESTANDAR), 9)


class PruebasReglaDosPorDia(BaseAgenda):
    def setUp(self):
        crear_vehiculo(self.escuela, "EST-002", ESTANDAR)

    def test_maximo_dos_por_dia(self):
        self.agendar(inicio=a_las(3, 8))
        self.agendar(inicio=a_las(3, 12))
        with self.assertRaisesMessage(
            reglas.ReglaRota, "Máximo 2 clases prácticas por día"
        ):
            self.agendar(inicio=a_las(3, 16))
        self.assertEqual(self.agendar(inicio=a_las(4, 8)).inicio, a_las(4, 8))

    def test_la_cancelada_a_tiempo_libera_el_dia_y_la_tardia_no(self):
        primera = self.agendar(inicio=a_las(3, 8))
        segunda = self.agendar(inicio=a_las(3, 12))
        reglas.cancelar(primera, self.alumno, self.alumno.membresias.get())
        self.agendar(inicio=a_las(3, 16))
        reglas.cancelar(
            segunda,
            self.alumno,
            self.alumno.membresias.get(),
            ahora=segunda.inicio - timedelta(hours=1),
        )
        with self.assertRaisesMessage(reglas.ReglaRota, "Máximo 2"):
            self.agendar(inicio=a_las(3, 18))

    def test_el_dia_es_el_local(self):
        """La 7:00 y las 19:00 del mismo día local cuentan juntas."""
        self.agendar(inicio=a_las(3, 7))
        self.agendar(inicio=a_las(3, 19))
        with self.assertRaisesMessage(reglas.ReglaRota, "Máximo 2"):
            self.agendar(inicio=a_las(3, 13))

    def test_no_dos_clases_a_la_misma_hora(self):
        self.agendar(inicio=a_las(3, 8))
        with self.assertRaisesMessage(
            reglas.ReglaRota, "Ya tienes una clase a esa hora"
        ):
            self.agendar(inicio=a_las(3, 8))


class PruebasReglaCancelacion(BaseAgenda):
    def setUp(self):
        self.clase = self.agendar(inicio=a_las(3, 10))
        self.membresia = self.alumno.membresias.get()

    def test_exactamente_24_horas_antes_no_es_tardia(self):
        clase = reglas.cancelar(
            self.clase,
            self.alumno,
            self.membresia,
            ahora=self.clase.inicio - timedelta(hours=24),
        )
        self.assertEqual(clase.estado, Clase.Estado.CANCELADA)

    def test_un_segundo_despues_ya_es_tardia(self):
        ahora = self.clase.inicio - timedelta(hours=24) + timedelta(seconds=1)
        clase = reglas.cancelar(self.clase, self.alumno, self.membresia, ahora=ahora)
        self.assertEqual(clase.estado, Clase.Estado.CANCELADA_TARDE)
        cambio = clase.historial.last()
        self.assertEqual(
            (cambio.de_estado, cambio.a_estado), ("agendada", "cancelada_tarde")
        )

    def test_no_se_cancela_una_clase_que_ya_empezo(self):
        with self.assertRaisesMessage(reglas.ReglaRota, "ya empezó"):
            reglas.cancelar(
                self.clase, self.alumno, self.membresia, ahora=self.clase.inicio
            )

    def test_no_se_cancela_dos_veces(self):
        reglas.cancelar(self.clase, self.alumno, self.membresia)
        with self.assertRaisesMessage(reglas.ReglaRota, "no se puede cancelar"):
            reglas.cancelar(self.clase, self.alumno, self.membresia)
        self.assertEqual(self.clase.historial.count(), 2)

    def test_el_alumno_no_cancela_la_clase_de_otro(self):
        with self.assertRaises(PermissionError):
            reglas.cancelar(self.clase, self.alumno2, self.alumno2.membresias.get())

    def test_aviso_por_correo_en_texto_y_html(self):
        mail.outbox.clear()
        reglas.cancelar(
            self.clase,
            self.alumno,
            self.membresia,
            ahora=self.clase.inicio - timedelta(hours=3),
        )
        correo = mail.outbox[0]
        self.assertIn("Clase cancelada", correo.subject)
        self.assertIn("cuenta como clase tomada", correo.body)
        self.assertEqual(
            set(correo.to), {self.alumno.email, self.clase.instructor.email}
        )
        self.assertIn("cuenta como clase tomada", correo.alternatives[0].content)


class PruebasReglaMantenimiento(BaseAgenda):
    def test_vehiculo_en_mantenimiento_no_se_agenda(self):
        Vehiculo.objects.filter(pk=self.estandar.pk).update(en_mantenimiento=True)
        with self.assertRaisesMessage(reglas.ReglaRota, "No hay vehículos"):
            self.agendar()

    def test_sus_clases_quedan_por_reprogramar_y_se_avisa(self):
        futura = self.agendar(inicio=a_las(3, 10))
        pasada = Clase.objects.create(
            escuela=self.escuela,
            alumno=self.alumno2,
            instructor=self.instructor,
            vehiculo=self.estandar,
            tipo_vehiculo=ESTANDAR,
            inicio=a_las(-1, 10),
        )
        mail.outbox.clear()
        afectadas = reglas.vehiculo_a_mantenimiento(self.estandar, self.recepcion)
        self.assertEqual(afectadas, [futura])
        futura.refresh_from_db()
        pasada.refresh_from_db()
        self.assertEqual(futura.estado, Clase.Estado.POR_REPROGRAMAR)
        self.assertEqual(pasada.estado, Clase.Estado.AGENDADA)
        cambio = futura.historial.last()
        self.assertEqual(cambio.usuario, self.recepcion)
        self.assertIn("mantenimiento", cambio.comentario)
        self.assertEqual(mail.outbox[0].to, [self.alumno.email])
        self.assertIn("reprogramar", mail.outbox[0].subject)

    def test_reprogramar_con_otro_vehiculo_libre(self):
        clase = self.agendar(inicio=a_las(3, 10))
        reglas.vehiculo_a_mantenimiento(self.estandar, self.recepcion)
        nuevo = crear_vehiculo(self.escuela, "EST-009", ESTANDAR)
        clase = reglas.reprogramar(
            clase, a_las(4, 9), self.alumno, self.alumno.membresias.get()
        )
        self.assertEqual(
            (clase.estado, clase.vehiculo, clase.inicio),
            (Clase.Estado.AGENDADA, nuevo, a_las(4, 9)),
        )
        # Reprogramar no gasta otra clase del saldo.
        self.assertEqual(reglas.disponibles(self.alumno, self.escuela, ESTANDAR), 9)
        self.assertEqual(
            list(clase.historial.values_list("a_estado", flat=True)),
            ["agendada", "por_reprogramar", "agendada"],
        )

    def test_reprogramar_sin_vehiculos_falla(self):
        clase = self.agendar(inicio=a_las(3, 10))
        reglas.vehiculo_a_mantenimiento(self.estandar, self.recepcion)
        with self.assertRaisesMessage(reglas.ReglaRota, "No hay vehículos"):
            reglas.reprogramar(
                clase, a_las(4, 9), self.alumno, self.alumno.membresias.get()
            )
        clase.refresh_from_db()
        self.assertEqual(clase.estado, Clase.Estado.POR_REPROGRAMAR)

    def test_cancelar_una_por_reprogramar_no_castiga(self):
        clase = self.agendar(inicio=a_las(1, 10))
        reglas.vehiculo_a_mantenimiento(self.estandar, self.recepcion)
        clase = reglas.cancelar(clase, self.alumno, self.alumno.membresias.get())
        self.assertEqual(clase.estado, Clase.Estado.CANCELADA)
        self.assertEqual(reglas.disponibles(self.alumno, self.escuela, ESTANDAR), 10)

    def test_solo_se_reprograma_lo_que_esta_por_reprogramar(self):
        clase = self.agendar(inicio=a_las(3, 10))
        with self.assertRaisesMessage(reglas.ReglaRota, "Solo se reprograman"):
            reglas.reprogramar(
                clase, a_las(4, 9), self.alumno, self.alumno.membresias.get()
            )


class PruebasTomada(BaseAgenda):
    def setUp(self):
        self.clase = self.agendar(inicio=a_las(3, 10), instructor=self.instructor)

    def test_el_instructor_la_marca_cuando_empezo(self):
        membresia = self.instructor.membresias.get()
        with self.assertRaisesMessage(reglas.ReglaRota, "todavía no empieza"):
            reglas.marcar_tomada(self.clase, self.instructor, membresia)
        clase = reglas.marcar_tomada(
            self.clase, self.instructor, membresia, ahora=self.clase.inicio
        )
        self.assertEqual(clase.estado, Clase.Estado.TOMADA)

    def test_otro_instructor_no_la_marca(self):
        with self.assertRaises(PermissionError):
            reglas.marcar_tomada(
                self.clase,
                self.instructor2,
                self.instructor2.membresias.get(),
                ahora=self.clase.inicio,
            )

    def test_ni_el_alumno_ni_recepcion(self):
        for usuario in [self.alumno, self.recepcion]:
            with self.assertRaises(PermissionError):
                reglas.marcar_tomada(
                    self.clase,
                    usuario,
                    usuario.membresias.get(),
                    ahora=self.clase.inicio,
                )

    def test_una_cancelada_no_se_marca(self):
        reglas.cancelar(self.clase, self.alumno, self.alumno.membresias.get())
        with self.assertRaisesMessage(reglas.ReglaRota, "no se puede marcar"):
            reglas.marcar_tomada(
                self.clase,
                self.direccion,
                self.direccion.membresias.get(),
                ahora=self.clase.inicio,
            )


class PruebasVistasAgenda(BaseAgenda):
    def setUp(self):
        self.clase = self.agendar(inicio=a_las(3, 10), instructor=self.instructor)

    def test_lista_de_clases_por_rol(self):
        esperado = {
            self.direccion: True,
            self.recepcion: True,
            self.instructor: True,
            self.instructor2: False,
            self.alumno: True,
            self.alumno2: False,
        }
        for usuario, la_ve in esperado.items():
            self.client.force_login(usuario)
            with self.subTest(usuario=usuario.username):
                respuesta = self.client.get(self.url("clases"))
                self.assertEqual(respuesta.status_code, 200)
                self.assertEqual(
                    self.url("detalle_clase", self.clase.pk) in respuesta.text, la_ve
                )
                codigo = 200 if la_ve else 404
                self.assertEqual(
                    self.client.get(
                        self.url("detalle_clase", self.clase.pk)
                    ).status_code,
                    codigo,
                )

    def test_otra_escuela_y_anonimo(self):
        self.client.force_login(self.ajeno)
        self.assertEqual(self.client.get(self.url("clases")).status_code, 404)
        self.assertEqual(
            self.client.get(self.url("detalle_clase", self.clase.pk)).status_code, 404
        )
        self.client.logout()
        self.assertEqual(self.client.get(self.url("clases")).status_code, 302)

    def test_agendar_por_rol(self):
        for usuario, codigo in [
            (self.alumno, 200),
            (self.recepcion, 200),
            (self.direccion, 403),
            (self.instructor, 403),
            (self.ajeno, 404),
        ]:
            self.client.force_login(usuario)
            with self.subTest(usuario=usuario.username):
                self.assertEqual(
                    self.client.get(self.url("agendar")).status_code, codigo
                )

    def test_alumno_agenda_desde_la_pagina(self):
        self.client.force_login(self.alumno2)
        mail.outbox.clear()
        fecha = a_las(4, 9)
        respuesta = self.client.post(
            self.url("agendar"),
            {"tipo": ESTANDAR, "fecha": fecha.date().isoformat(), "hora": 9},
        )
        clase = Clase.objects.get(alumno=self.alumno2)
        self.assertRedirects(respuesta, self.url("detalle_clase", clase.pk))
        self.assertEqual(clase.inicio, fecha)
        self.assertIn("Clase agendada", mail.outbox[0].subject)
        self.assertIn(self.url("detalle_clase", clase.pk), mail.outbox[0].body)

    def test_el_alumno_no_agenda_para_otro(self):
        self.client.force_login(self.alumno2)
        fecha = a_las(4, 9)
        self.client.post(
            self.url("agendar"),
            {
                "tipo": ESTANDAR,
                "fecha": fecha.date().isoformat(),
                "hora": 9,
                "alumno": self.alumno.pk,
            },
        )
        self.assertEqual(Clase.objects.get(inicio=fecha).alumno, self.alumno2)

    def test_recepcion_agenda_para_un_alumno(self):
        self.client.force_login(self.recepcion)
        fecha = a_las(5, 9)
        self.client.post(
            self.url("agendar"),
            {
                "alumno": self.alumno2.pk,
                "tipo": ESTANDAR,
                "fecha": fecha.date().isoformat(),
                "hora": 9,
            },
        )
        clase = Clase.objects.get(inicio=fecha)
        self.assertEqual(clase.alumno, self.alumno2)
        self.assertEqual(clase.historial.get().usuario, self.recepcion)

    def test_regla_rota_se_muestra_en_el_formulario(self):
        self.client.force_login(self.alumno2)
        respuesta = self.client.post(
            self.url("agendar"),
            {"tipo": ESTANDAR, "fecha": a_las(3, 10).date().isoformat(), "hora": 10},
        )
        self.assertContains(respuesta, "No hay vehículos")

    def test_hora_fuera_del_horario_por_post(self):
        self.client.force_login(self.alumno2)
        respuesta = self.client.post(
            self.url("agendar"),
            {"tipo": ESTANDAR, "fecha": a_las(3, 10).date().isoformat(), "hora": 23},
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Clase.objects.filter(alumno=self.alumno2).exists())

    def test_cancelar_por_rol(self):
        url = self.url("cancelar_clase", self.clase.pk)
        self.client.force_login(self.instructor)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.client.force_login(self.alumno2)
        self.assertEqual(self.client.post(url).status_code, 404)
        self.client.force_login(self.alumno)
        respuesta = self.client.post(url, {"comentario": "Me enfermé"})
        self.assertRedirects(respuesta, self.url("detalle_clase", self.clase.pk))
        self.clase.refresh_from_db()
        self.assertEqual(self.clase.estado, Clase.Estado.CANCELADA)
        self.assertEqual(self.clase.historial.last().comentario, "Me enfermé")

    def test_cancelar_tarde_por_la_vista(self):
        self.client.force_login(self.alumno)
        with patch(
            "django.utils.timezone.now",
            return_value=self.clase.inicio - timedelta(hours=5),
        ):
            respuesta = self.client.post(
                self.url("cancelar_clase", self.clase.pk), follow=True
            )
        self.assertContains(respuesta, "cuenta como tomada")

    def test_marcar_tomada_por_la_vista(self):
        url = self.url("clase_tomada", self.clase.pk)
        self.client.force_login(self.instructor2)
        self.assertEqual(self.client.post(url).status_code, 404)
        self.client.force_login(self.alumno)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.client.force_login(self.instructor)
        with patch(
            "django.utils.timezone.now",
            return_value=self.clase.inicio + timedelta(minutes=5),
        ):
            self.client.post(url)
        self.clase.refresh_from_db()
        self.assertEqual(self.clase.estado, Clase.Estado.TOMADA)

    def test_las_acciones_no_aceptan_get(self):
        self.client.force_login(self.alumno)
        self.assertEqual(
            self.client.get(self.url("cancelar_clase", self.clase.pk)).status_code, 405
        )

    def test_transicion_invalida_enviada_a_mano(self):
        reglas.cancelar(self.clase, self.alumno, self.alumno.membresias.get())
        self.client.force_login(self.direccion)
        with patch("django.utils.timezone.now", return_value=self.clase.inicio):
            respuesta = self.client.post(
                self.url("clase_tomada", self.clase.pk), follow=True
            )
        self.assertContains(respuesta, "no se puede marcar como tomada")
        self.clase.refresh_from_db()
        self.assertEqual(self.clase.estado, Clase.Estado.CANCELADA)

    def test_detalle_muestra_el_historial(self):
        reglas.cancelar(
            self.clase,
            self.recepcion,
            self.recepcion.membresias.get(),
            "Lo pidió por teléfono",
        )
        self.client.force_login(self.alumno)
        respuesta = self.client.get(self.url("detalle_clase", self.clase.pk))
        self.assertContains(respuesta, "Lo pidió por teléfono")
        self.assertContains(respuesta, self.recepcion.nombre_visible)
        # El alumno ve nombres, no los correos de los demás.
        self.assertNotContains(respuesta, self.recepcion.email)
        self.assertNotContains(respuesta, self.clase.instructor.email)

    def test_reprogramar_por_la_vista(self):
        reglas.vehiculo_a_mantenimiento(self.estandar, self.direccion)
        Vehiculo.objects.filter(pk=self.estandar.pk).update(en_mantenimiento=False)
        self.client.force_login(self.alumno)
        fecha = a_las(6, 15)
        respuesta = self.client.post(
            self.url("reprogramar_clase", self.clase.pk),
            {"fecha": fecha.date().isoformat(), "hora": 15},
        )
        self.assertRedirects(respuesta, self.url("detalle_clase", self.clase.pk))
        self.clase.refresh_from_db()
        self.assertEqual(
            (self.clase.estado, self.clase.inicio), (Clase.Estado.AGENDADA, fecha)
        )

    def test_mantenimiento_desde_la_vista_mueve_las_clases(self):
        self.client.force_login(self.recepcion)
        respuesta = self.client.post(
            self.url("mantenimiento_vehiculo", self.estandar.pk),
            {"accion": "entrar"},
            follow=True,
        )
        self.assertContains(respuesta, "Clases por reprogramar: 1")
        self.clase.refresh_from_db()
        self.assertEqual(self.clase.estado, Clase.Estado.POR_REPROGRAMAR)

    def test_lista_sin_n_mas_1_y_paginada_con_filtros(self):
        crear_vehiculo(self.escuela, "EST-002", ESTANDAR)
        comprar(self.alumno, self.escuela, practicas=20)
        comprar(self.alumno2, self.escuela, practicas=20)
        for dia in range(4, 30):
            alumno = self.alumno if dia % 2 else self.alumno2
            self.agendar(alumno=alumno, inicio=a_las(dia, 9))
        self.client.force_login(self.recepcion)
        url = self.url("clases") + "?estado=agendada"
        self.client.get(url)
        with self.assertNumQueries(8):
            respuesta = self.client.get(url)
        self.assertContains(respuesta, "estado=agendada&amp;page=2")

    def test_instructores_con_sus_conteos(self):
        self.client.force_login(self.direccion)
        respuesta = self.client.get(self.url("instructores"))
        self.assertContains(respuesta, self.instructor.email)
        self.assertEqual(
            respuesta.context["instructores"].get(usuario=self.instructor).proximas, 1
        )
        self.client.force_login(self.alumno)
        self.assertEqual(self.client.get(self.url("instructores")).status_code, 403)
