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
    Cadastro do próprio morador (RF17). O morador escolhe o bloco e, em
    seguida, o número entre os apartamentos daquele bloco cadastrados pela
    coordenação. O servidor confere se o par (bloco, numero) existe.
    Zeladores e coordenação são cadastrados pela coordenação no Admin (T05).
    """

    bloco = forms.ChoiceField(label="Bloco")
    numero = forms.CharField(
        label="Número do apartamento",
        widget=forms.Select(),
        error_messages={"required": "Selecione o número do apartamento."},
    )

    field_order = ["nome", "email", "bloco", "numero", "password1", "password2"]

    class Meta:
        model = Usuario
        fields = ("nome", "email")
        labels = {"nome": "Nome completo", "email": "E-mail"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apartamentos_por_bloco = {}
        for bloco, numero in Apartamento.objects.values_list("bloco", "numero"):
            self.apartamentos_por_bloco.setdefault(bloco, []).append(numero)
        for numeros in self.apartamentos_por_bloco.values():
            numeros.sort(key=lambda n: (len(n), n))

        nomes = dict(Apartamento.BLOCO_CHOICES)
        self.fields["bloco"].choices = [("", "Selecione o bloco")] + [
            (b, nomes.get(b, f"Bloco {b}")) for b in sorted(self.apartamentos_por_bloco)
        ]

        # Sem JavaScript (ou após erro), a lista de números já vem do bloco enviado.
        bloco_escolhido = self.data.get("bloco") if self.is_bound else None
        numeros = self.apartamentos_por_bloco.get(bloco_escolhido, [])
        vazio = "Selecione o número" if numeros else "Escolha o bloco primeiro"
        self.fields["numero"].widget.choices = [("", vazio)] + [(n, n) for n in numeros]

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if Usuario.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Já existe uma conta com este e-mail.")
        return email

    def clean(self):
        dados = super().clean()
        bloco, numero = dados.get("bloco"), dados.get("numero")
        if bloco and numero:
            try:
                dados["apartamento"] = Apartamento.objects.get(bloco=bloco, numero=numero)
            except Apartamento.DoesNotExist:
                self.add_error(
                    "numero",
                    f"O apartamento {bloco}-{numero} não está cadastrado. Procure a coordenação.",
                )
        return dados

    def save(self, commit=True):
        usuario = super().save(commit=False)
        usuario.perfil = Usuario.MORADOR
        usuario.apartamento = self.cleaned_data["apartamento"]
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
