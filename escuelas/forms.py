from django import forms

from .models import Escuela, Invitacion, Rol


class FormularioEscuela(forms.ModelForm):
    class Meta:
        model = Escuela
        fields = ["nombre", "descripcion", "direccion", "telefono", "logo"]
        widgets = {"descripcion": forms.Textarea(attrs={"rows": 3})}


class FormularioInvitacion(forms.ModelForm):
    """Dirección invita a cualquier rol; recepción solo invita alumnos."""

    class Meta:
        model = Invitacion
        fields = ["correo", "rol"]

    def __init__(self, *args, escuela, membresia, **kwargs):
        super().__init__(*args, **kwargs)
        self.escuela = escuela
        if membresia.rol == Rol.DIRECCION:
            self.fields["rol"].choices = Rol.choices
        else:
            self.fields["rol"].choices = [(Rol.ALUMNO, Rol.ALUMNO.label)]

    def clean_correo(self):
        correo = self.cleaned_data["correo"].strip().lower()
        if self.escuela.membresias.filter(usuario__email__iexact=correo).exists():
            raise forms.ValidationError("Esa persona ya es miembro de la escuela.")
        if self.escuela.invitaciones.filter(
            correo__iexact=correo, aceptada__isnull=True
        ).exists():
            raise forms.ValidationError(
                "Ya hay una invitación pendiente para ese correo."
            )
        return correo
