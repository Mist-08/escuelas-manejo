from datetime import datetime, time

from django import forms
from django.contrib.auth import get_user_model
from django.utils import timezone

from escuelas.models import Rol

from .models import Paquete, TipoVehiculo, Vehiculo


class FormularioPaquete(forms.ModelForm):
    class Meta:
        model = Paquete
        fields = [
            "nombre",
            "tipo",
            "clases_teoricas",
            "clases_practicas",
            "precio",
            "descripcion",
            "activo",
        ]
        widgets = {"descripcion": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, escuela, **kwargs):
        super().__init__(*args, **kwargs)
        # La escuela la pone la vista, pero se necesita aquí para validar el nombre único.
        self.instance.escuela = escuela

    def clean_nombre(self):
        # La escuela no es campo del formulario, así que Django no revisa solo esta regla.
        nombre = self.cleaned_data["nombre"].strip()
        repetidos = Paquete.objects.filter(
            escuela=self.instance.escuela, nombre__iexact=nombre
        )
        if repetidos.exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Ya tienes un paquete con ese nombre.")
        return nombre


class FormularioVehiculo(forms.ModelForm):
    class Meta:
        model = Vehiculo
        fields = [
            "placas",
            "marca",
            "modelo",
            "anio",
            "tipo",
            "foto",
            "tarjeta_circulacion",
        ]
        widgets = {
            "foto": forms.ClearableFileInput(attrs={"accept": "image/*"}),
            "tarjeta_circulacion": forms.ClearableFileInput(
                attrs={"accept": "application/pdf"}
            ),
        }

    def __init__(self, *args, escuela, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.escuela = escuela

    def clean_placas(self):
        return self.cleaned_data["placas"].strip().upper()


def opciones_de_hora():
    from .reglas import HORA_APERTURA, HORA_CIERRE

    return [(hora, f"{hora}:00") for hora in range(HORA_APERTURA, HORA_CIERRE)]


class FormularioHorario(forms.Form):
    """Fecha y hora de una clase, y opcionalmente el instructor."""

    fecha = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    hora = forms.TypedChoiceField(coerce=int, choices=opciones_de_hora)
    instructor = forms.ModelChoiceField(
        queryset=None, required=False, empty_label="El que esté libre"
    )

    def __init__(self, *args, escuela, **kwargs):
        super().__init__(*args, **kwargs)
        self.escuela = escuela
        self.fields["instructor"].queryset = (
            get_user_model()
            .objects.filter(membresias__escuela=escuela, membresias__rol=Rol.INSTRUCTOR)
            .order_by("email")
        )
        self.fields["instructor"].label_from_instance = (
            lambda usuario: usuario.nombre_visible
        )

    def clean(self):
        datos = super().clean()
        if datos.get("fecha") and datos.get("hora") is not None:
            datos["inicio"] = datetime.combine(
                datos["fecha"],
                time(datos["hora"]),
                tzinfo=timezone.get_current_timezone(),
            )
        return datos


class FormularioAgendar(FormularioHorario):
    tipo = forms.ChoiceField(label="Transmisión", choices=TipoVehiculo.choices)
    alumno = forms.ModelChoiceField(queryset=None, required=False)

    field_order = ["alumno", "tipo", "fecha", "hora", "instructor"]

    def __init__(self, *args, membresia, **kwargs):
        super().__init__(*args, **kwargs)
        if membresia.rol == Rol.ALUMNO:
            # El alumno agenda para sí mismo.
            del self.fields["alumno"]
        else:
            self.fields["alumno"].required = True
            self.fields["alumno"].queryset = (
                get_user_model()
                .objects.filter(
                    membresias__escuela=self.escuela, membresias__rol=Rol.ALUMNO
                )
                .order_by("email")
            )
            # Recepción sí ve el correo, para distinguir a dos alumnos con el mismo nombre.
            self.fields["alumno"].label_from_instance = (
                lambda usuario: f"{usuario.nombre_visible} ({usuario.email})"
            )
