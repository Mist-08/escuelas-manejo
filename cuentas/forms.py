from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserChangeForm, UserCreationForm


class FormularioCreacionUsuario(UserCreationForm):
    class Meta:
        model = get_user_model()
        fields = ("email", "username")


class FormularioCambioUsuario(UserChangeForm):
    class Meta:
        model = get_user_model()
        fields = ("email", "username")


class FormularioRegistro(forms.Form):
    """Campos extra del registro de allauth (ACCOUNT_SIGNUP_FORM_CLASS)."""

    first_name = forms.CharField(label="Nombre", max_length=150)
    last_name = forms.CharField(label="Apellidos", max_length=150)

    def signup(self, request, user):
        user.first_name = self.cleaned_data["first_name"].strip()
        user.last_name = self.cleaned_data["last_name"].strip()
        user.save(update_fields=["first_name", "last_name"])


class FormularioPerfil(forms.ModelForm):
    class Meta:
        model = get_user_model()
        fields = ("first_name", "last_name")
        labels = {"first_name": "Nombre", "last_name": "Apellidos"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            campo.required = True
