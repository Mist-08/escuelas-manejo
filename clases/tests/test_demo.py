import shutil
import tempfile
from io import StringIO

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from escuelas.fabricas import crear_escuela
from examen.models import Pregunta

from ..models import Paquete, Vehiculo

MEDIA_PRUEBAS = tempfile.mkdtemp()


def tearDownModule():
    shutil.rmtree(MEDIA_PRUEBAS, ignore_errors=True)


@override_settings(MEDIA_ROOT=MEDIA_PRUEBAS)
class PruebasDatosDeEjemplo(TestCase):
    def test_carga_todo_y_no_duplica(self):
        escuela = crear_escuela("Autoescuela Centro")
        for _ in range(2):
            call_command("cargar_demo", escuela.slug, stdout=StringIO())
        self.assertEqual(Paquete.objects.filter(escuela=escuela).count(), 3)
        self.assertEqual(Vehiculo.objects.filter(escuela=escuela).count(), 5)
        self.assertEqual(Pregunta.objects.filter(escuela=escuela).count(), 18)
        vehiculo = Vehiculo.objects.get(placas="TRA-5150")
        self.assertTrue(vehiculo.miniatura.name.endswith("-mini.jpg"))
        self.assertTrue(vehiculo.tarjeta_circulacion.name.endswith(".pdf"))

    def test_escuela_inexistente(self):
        with self.assertRaises(CommandError):
            call_command("cargar_demo", "no-existe", stdout=StringIO())
