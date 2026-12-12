from django import forms

from .models import Paquete, Vehiculo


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
        repetidos = Paquete.objects.filter(escuela=self.instance.escuela, nombre__iexact=nombre)
        if repetidos.exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Ya tienes un paquete con ese nombre.")
        return nombre


class FormularioVehiculo(forms.ModelForm):
    class Meta:
        model = Vehiculo
        fields = ["placas", "marca", "modelo", "anio", "tipo", "foto", "tarjeta_circulacion"]
        widgets = {
            "foto": forms.ClearableFileInput(attrs={"accept": "image/*"}),
            "tarjeta_circulacion": forms.ClearableFileInput(attrs={"accept": "application/pdf"}),
        }

    def __init__(self, *args, escuela, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.escuela = escuela

    def clean_placas(self):
        return self.cleaned_data["placas"].strip().upper()
