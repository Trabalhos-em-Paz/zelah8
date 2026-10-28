from django import forms
from django.contrib.auth.forms import AuthenticationForm, BaseUserCreationForm

from .models import Apartamento, OrdemServico, Usuario


class LoginForm(AuthenticationForm):
    """Login por e-mail (RF17, RNF04)."""

    username = forms.EmailField(
        label="E-mail",
        widget=forms.EmailInput(attrs={"autofocus": True, "autocomplete": "email"}),
    )

    error_messages = {
        "invalid_login": "E-mail ou senha incorretos.",
        "inactive": "Esta conta está desativada. Procure a coordenação.",
    }

    def clean_username(self):
        return self.cleaned_data["username"].strip().lower()


class CadastroMoradorForm(BaseUserCreationForm):
    """
    Cadastro do próprio morador, vinculado a um apartamento já existente.
    Zeladores e coordenação são cadastrados pela coordenação no Admin (T05).
    """

    apartamento = forms.ModelChoiceField(
        queryset=Apartamento.objects.order_by("bloco", "numero"),
        empty_label="Selecione o seu apartamento",
    )

    class Meta:
        model = Usuario
        fields = ("nome", "email", "apartamento")
        labels = {"nome": "Nome completo", "email": "E-mail"}

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if Usuario.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Já existe uma conta com este e-mail.")
        return email

    def save(self, commit=True):
        usuario = super().save(commit=False)
        usuario.perfil = Usuario.MORADOR
        if commit:
            usuario.save()
        return usuario


class AberturaOSForm(forms.Form):
    """Abertura de OS pelo morador (RF01). O apartamento vem da conta."""

    categoria = forms.ChoiceField(
        label="Tipo de problema",
        choices=[("", "Selecione")] + list(OrdemServico.CATEGORIA_CHOICES),
    )
    descricao = forms.CharField(
        label="O que está acontecendo?",
        min_length=10,
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 5, "placeholder": "Ex.: a tomada ao lado da cama parou de funcionar ontem à noite."}),
        error_messages={"min_length": "Descreva o problema com pelo menos 10 caracteres."},
    )
    disponibilidade = forms.CharField(
        label="Quando o zelador pode entrar no apartamento?",
        max_length=120,
        widget=forms.TextInput(attrs={"placeholder": "Ex.: seg a sex, depois das 18h"}),
    )

    def clean_descricao(self):
        return self.cleaned_data["descricao"].strip()

    def clean_disponibilidade(self):
        return self.cleaned_data["disponibilidade"].strip()
