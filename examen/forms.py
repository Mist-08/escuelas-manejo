from django import forms
from django.forms import BaseInlineFormSet, inlineformset_factory

from .models import Opcion, Pregunta, Tema


class FormularioTema(forms.ModelForm):
    class Meta:
        model = Tema
        fields = ["nombre"]

    def __init__(self, *args, escuela, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.escuela = escuela

    def clean_nombre(self):
        nombre = self.cleaned_data["nombre"].strip()
        if Tema.objects.filter(
            escuela=self.instance.escuela, nombre__iexact=nombre
        ).exists():
            raise forms.ValidationError("Ese tema ya existe.")
        return nombre


class FormularioPregunta(forms.ModelForm):
    class Meta:
        model = Pregunta
        fields = ["tema", "texto", "activa"]
        widgets = {"texto": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, escuela, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.escuela = escuela
        # Solo los temas de esta escuela.
        self.fields["tema"].queryset = escuela.temas.all()


class BaseOpciones(BaseInlineFormSet):
    def clean(self):
        super().clean()
        llenas = [
            formulario
            for formulario in self.forms
            if formulario.cleaned_data and formulario.cleaned_data.get("texto")
        ]
        if len(llenas) < 2:
            raise forms.ValidationError("Escribe al menos 2 opciones.")
        correctas = sum(
            1 for formulario in llenas if formulario.cleaned_data.get("correcta")
        )
        if correctas != 1:
            raise forms.ValidationError("Marca exactamente una opción correcta.")


Opciones = inlineformset_factory(
    Pregunta,
    Opcion,
    formset=BaseOpciones,
    fields=["texto", "correcta"],
    extra=4,
    max_num=6,
    can_delete=False,
)
