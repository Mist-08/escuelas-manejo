from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.urls import reverse_lazy
from django.views.generic import UpdateView

from .forms import FormularioPerfil


class VistaPerfil(LoginRequiredMixin, UpdateView):
    form_class = FormularioPerfil
    template_name = "cuentas/perfil.html"
    success_url = reverse_lazy("perfil")

    def get_object(self, queryset=None):
        return self.request.user

    def form_valid(self, form):
        messages.success(self.request, "Guardamos tu nombre.")
        return super().form_valid(form)
