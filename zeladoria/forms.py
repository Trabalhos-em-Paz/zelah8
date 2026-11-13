import re
from datetime import timedelta
from decimal import Decimal

from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm, BaseUserCreationForm

from .models import Apartamento, Material, OrdemServico, Usuario
from .validacoes import normalizar_celular


def apartamento_digitado(texto):
    """
    Converte o apartamento digitado como aparece na tela ("A-101", "a101",
    "A 101") no cadastro correspondente. Vazio devolve None; formato errado ou
    apartamento inexistente levantam ValidationError com a explicação.
    """
    texto = (texto or "").strip()
    if not texto:
        return None
    achado = re.fullmatch(r"([A-Za-z])\s*-?\s*(\d{1,4})", texto)
    if not achado:
        raise forms.ValidationError("Use o formato bloco-número, ex.: A-101.")
    bloco, numero = achado.group(1).upper(), str(int(achado.group(2)))
    try:
        return Apartamento.objects.get(bloco=bloco, numero=numero)
    except Apartamento.DoesNotExist:
        raise forms.ValidationError(f"O apartamento {bloco}-{numero} não está cadastrado.")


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


class SelecaoApartamentoMixin:
    """
    Campos de bloco e número, com a lista de números dependente do bloco.
    Só aceita pares (bloco, numero) cadastrados pela coordenação.
    Usado no cadastro e na troca de apartamento do morador.
    """

    def configurar_apartamento(self):
        self.fields["bloco"] = forms.ChoiceField(label="Bloco")
        self.fields["numero"] = forms.CharField(
            label="Número do apartamento",
            widget=forms.Select(),
            error_messages={"required": "Selecione o número do apartamento."},
        )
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
        bloco_escolhido = self.data.get("bloco") if self.is_bound else self.initial.get("bloco")
        numeros = self.apartamentos_por_bloco.get(bloco_escolhido, [])
        vazio = "Selecione o número" if numeros else "Escolha o bloco primeiro"
        self.fields["numero"].widget.choices = [("", vazio)] + [(n, n) for n in numeros]

    def apartamento_escolhido(self, dados):
        bloco, numero = dados.get("bloco"), dados.get("numero")
        if not (bloco and numero):
            return None
        try:
            return Apartamento.objects.get(bloco=bloco, numero=numero)
        except Apartamento.DoesNotExist:
            self.add_error(
                "numero",
                f"O apartamento {bloco}-{numero} não está cadastrado. Procure a coordenação.",
            )
            return None


class CadastroMoradorForm(SelecaoApartamentoMixin, BaseUserCreationForm):
    """
    Cadastro do próprio morador (RF17), com e-mail institucional obrigatório.
    O morador escolhe o bloco e, em seguida, o número entre os apartamentos
    daquele bloco cadastrados pela coordenação.
    Zeladores e coordenação são cadastrados pela coordenação no Admin (T05).
    """

    field_order = ["nome", "email", "celular", "bloco", "numero", "password1", "password2"]

    class Meta:
        model = Usuario
        fields = ("nome", "email", "celular")
        labels = {"nome": "Nome completo", "email": "E-mail institucional", "celular": "Celular (WhatsApp)"}
        help_texts = {"celular": "Usado só pela coordenação, para falar com você sobre as suas OS."}
        widgets = {"celular": forms.TextInput(attrs={
            "inputmode": "tel", "autocomplete": "tel", "placeholder": "(12) 99999-9999",
        })}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.configurar_apartamento()
        self.order_fields(self.field_order)
        self.fields["celular"].required = True
        dominios = settings.ZELAH8_DOMINIOS_EMAIL
        if dominios:
            self.fields["email"].help_text = "Use o e-mail " + " ou ".join(f"@{d}" for d in dominios) + "."
            self.fields["email"].widget.attrs["placeholder"] = f"nome@{dominios[0]}"

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        dominios = settings.ZELAH8_DOMINIOS_EMAIL
        dominio = email.rsplit("@", 1)[-1]
        if dominios and dominio not in dominios:
            raise forms.ValidationError(
                "Use o seu e-mail institucional (" + " ou ".join(f"@{d}" for d in dominios) + ")."
            )
        if Usuario.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Já existe uma conta com este e-mail.")
        return email

    def clean_celular(self):
        return normalizar_celular(self.cleaned_data.get("celular", ""))

    def clean(self):
        dados = super().clean()
        dados["apartamento"] = self.apartamento_escolhido(dados)
        return dados

    def save(self, commit=True):
        usuario = super().save(commit=False)
        usuario.perfil = Usuario.MORADOR
        usuario.apartamento = self.cleaned_data["apartamento"]
        if commit:
            usuario.save()
        return usuario


class MudancaApartamentoForm(SelecaoApartamentoMixin, forms.Form):
    """Troca de apartamento pelo próprio morador, confirmada com a senha."""

    senha = forms.CharField(
        label="Sua senha",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
        help_text="Para confirmar que é você.",
    )

    def __init__(self, usuario, *args, **kwargs):
        self.usuario = usuario
        if usuario.apartamento_id and "initial" not in kwargs:
            kwargs["initial"] = {"bloco": usuario.apartamento.bloco, "numero": usuario.apartamento.numero}
        super().__init__(*args, **kwargs)
        self.configurar_apartamento()
        self.order_fields(["bloco", "numero", "senha"])

    def clean_senha(self):
        senha = self.cleaned_data["senha"]
        if not self.usuario.check_password(senha):
            raise forms.ValidationError("Senha incorreta.")
        return senha

    def clean(self):
        dados = super().clean()
        novo = self.apartamento_escolhido(dados)
        if novo and novo == self.usuario.apartamento:
            self.add_error("numero", "Este já é o seu apartamento.")
            novo = None
        dados["apartamento"] = novo
        return dados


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


class FiltroPainelForm(forms.Form):
    """Filtros do painel da coordenação (T11, RF03). Todos são opcionais."""

    SEM_ZELADOR = "sem"

    q = forms.CharField(
        label="Buscar", required=False, max_length=100,
        widget=forms.TextInput(attrs={"placeholder": "Protocolo, descrição ou nome", "type": "search"}),
    )
    status = forms.ChoiceField(label="Status", required=False)
    categoria = forms.ChoiceField(label="Categoria", required=False)
    bloco = forms.ChoiceField(label="Bloco", required=False)
    apartamento = forms.CharField(
        label="Apartamento", required=False, max_length=10,
        widget=forms.TextInput(attrs={"placeholder": "Ex.: A-101"}),
    )
    zelador = forms.ChoiceField(label="Zelador", required=False)
    prioridade = forms.ChoiceField(label="Prioridade", required=False)
    ordem = forms.ChoiceField(
        label="Ordenar por", required=False,
        choices=[("", "Mais recentes"), ("prioridade", "Mais urgentes primeiro")],
    )
    restricao = forms.BooleanField(label="Só unidades com restrição financeira", required=False, label_suffix="")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["prioridade"].choices = [("", "Todas")] + list(OrdemServico.PRIORIDADE_CHOICES)
        self.fields["status"].choices = [("", "Todos")] + list(OrdemServico.STATUS_CHOICES)
        self.fields["categoria"].choices = [("", "Todas")] + list(OrdemServico.CATEGORIA_CHOICES)
        self.fields["bloco"].choices = [("", "Todos")] + list(Apartamento.BLOCO_CHOICES)
        zeladores = Usuario.objects.filter(perfil=Usuario.ZELADOR).order_by("nome")
        self.fields["zelador"].choices = (
            [("", "Todos"), (self.SEM_ZELADOR, "Sem zelador")]
            + [(str(z.pk), z.nome) for z in zeladores]
        )

    def clean_apartamento(self):
        return apartamento_digitado(self.cleaned_data.get("apartamento", ""))

    def filtrar(self, consulta):
        """Aplica os filtros válidos; um filtro com erro é simplesmente ignorado."""
        dados = self.cleaned_data if self.is_valid() else {
            k: v for k, v in getattr(self, "cleaned_data", {}).items() if k not in self.errors
        }
        if dados.get("status"):
            consulta = consulta.por_status(dados["status"])
        if dados.get("categoria"):
            consulta = consulta.por_categoria(dados["categoria"])
        if dados.get("prioridade"):
            consulta = consulta.filter(prioridade=dados["prioridade"])
        if dados.get("restricao"):
            consulta = consulta.filter(apartamento__restricao_financeira=True)
        if dados.get("bloco"):
            consulta = consulta.por_bloco(dados["bloco"])
        if dados.get("apartamento"):
            consulta = consulta.por_apartamento(dados["apartamento"])
        zelador = dados.get("zelador")
        if zelador == self.SEM_ZELADOR:
            consulta = consulta.sem_zelador()
        elif zelador:
            consulta = consulta.filter(zelador_id=int(zelador))
        return consulta.buscar(dados.get("q"))

    @property
    def tem_filtro(self):
        return any(self.data.get(campo) for campo in self.fields if campo != "ordem")

    @property
    def por_prioridade(self):
        return self.data.get("ordem") == "prioridade"


# ---------------------------------------------------------------------------
# Ações da coordenação sobre a OS (T12 — RF04, RF05)
# ---------------------------------------------------------------------------
def zeladores_ativos():
    """Zeladores que podem receber OS: perfil ZELADOR e conta ativa (CT-P08)."""
    return Usuario.objects.filter(perfil=Usuario.ZELADOR, ativo=True).order_by("nome")


class ZeladorChoiceField(forms.ModelChoiceField):
    """Lista de zeladores mostrando só o nome (o __str__ do Usuario traz o perfil)."""

    def label_from_instance(self, obj):
        return obj.nome


class CategorizacaoForm(forms.Form):
    """
    Categorizar a OS (RF05) e, opcionalmente, já atribuí-la a um zelador
    (RF04). Usado na tela da OS quando ela está RECEBIDO.
    """

    categoria = forms.ChoiceField(label="Categoria", choices=OrdemServico.CATEGORIA_CHOICES)
    # Opcional: sem ela a prioridade sugerida na abertura é mantida (RF06).
    prioridade = forms.ChoiceField(label="Prioridade", choices=OrdemServico.PRIORIDADE_CHOICES, required=False)
    zelador = ZeladorChoiceField(
        label="Atribuir a", queryset=Usuario.objects.none(), required=False,
        empty_label="Atribuir depois",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["zelador"].queryset = zeladores_ativos()


class AtribuicaoForm(forms.Form):
    """Atribuir ou reatribuir a OS a um zelador ativo (RF04)."""

    zelador = ZeladorChoiceField(
        label="Zelador", queryset=Usuario.objects.none(), empty_label="Selecione o zelador",
        error_messages={"invalid_choice": "Escolha um zelador ativo da lista."},
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["zelador"].queryset = zeladores_ativos()


class PriorizacaoForm(forms.Form):
    """Prioridade da OS conforme urgência e tipo (RF06)."""

    prioridade = forms.ChoiceField(label="Prioridade", choices=OrdemServico.PRIORIDADE_CHOICES)


# ---------------------------------------------------------------------------
# Observações (RF10)
# ---------------------------------------------------------------------------
class ObservacaoForm(forms.Form):
    texto = forms.CharField(
        label="Nova observação",
        max_length=1000,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Ex.: cheguei às 18h e não havia ninguém no apartamento."}),
        help_text="Fica visível para o morador, o zelador da OS e a coordenação.",
        error_messages={"required": "Escreva a observação antes de enviar."},
    )


# ---------------------------------------------------------------------------
# Recusa de serviço não atendido pela zeladoria (RF11)
# ---------------------------------------------------------------------------
class RecusaForm(forms.Form):
    motivo = forms.CharField(
        label="Motivo da recusa", max_length=1000,
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Ex.: ar-condicionado não é atendido pela zeladoria."}),
        error_messages={"required": "Informe o motivo da recusa."},
    )
    orientacao = forms.CharField(
        label="Orientação ao morador", max_length=1000,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Ex.: procure a empresa de manutenção indicada pela administração do H8."}),
        help_text="O morador vê o motivo e esta orientação na tela da OS. Indique um técnico externo, se houver.",
        error_messages={"required": "Escreva a orientação ao morador."},
    )


# ---------------------------------------------------------------------------
# Restrição financeira da unidade (RF13)
# ---------------------------------------------------------------------------
class RestricaoForm(forms.Form):
    restricao_financeira = forms.BooleanField(
        label="Unidade com restrição financeira (inadimplência)", required=False, label_suffix="",
        help_text="Informação mantida pela coordenação e visível só para ela.",
    )


class BuscaApartamentoForm(forms.Form):
    """Busca do histórico de uma unidade pelo texto da tela (RF14)."""

    apartamento = forms.CharField(
        label="Apartamento", max_length=10,
        widget=forms.TextInput(attrs={"placeholder": "Ex.: A-101", "type": "search"}),
    )

    def clean_apartamento(self):
        return apartamento_digitado(self.cleaned_data.get("apartamento", ""))


# ---------------------------------------------------------------------------
# Materiais (RF15, RF16)
# ---------------------------------------------------------------------------
class MaterialChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.nome} ({obj.unidade_medida})"


class ConsumoForm(forms.Form):
    """Material usado na OS (RF15). Aceita vírgula decimal: "1,5"."""

    material = MaterialChoiceField(label="Material", queryset=Material.objects.none(), empty_label="Selecione o material")
    quantidade = forms.DecimalField(
        label="Quantidade", min_value=Decimal("0.01"), max_value=Decimal("9999"), max_digits=10, decimal_places=2,
        localize=True, widget=forms.TextInput(attrs={"inputmode": "decimal", "placeholder": "Ex.: 2"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["material"].queryset = Material.objects.order_by("nome")


class FaltaMaterialForm(forms.Form):
    """Aviso de material em falta (RF16), com um comentário opcional."""

    material = MaterialChoiceField(label="Material em falta", queryset=Material.objects.none(),
                                   empty_label="Selecione o material")
    observacao = forms.CharField(
        label="Comentário (opcional)", required=False, max_length=1000,
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Ex.: preciso de 2 unidades; o modelo é o de 20 A."}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["material"].queryset = Material.objects.order_by("nome")


# ---------------------------------------------------------------------------
# OS relatada por terceiro (RF12)
# ---------------------------------------------------------------------------
class OSTerceiroForm(AberturaOSForm):
    """
    A coordenação registra uma OS relatada por quem não tem conta (RF12).
    Reaproveita as regras da abertura pelo morador (AberturaOSForm) e
    acrescenta o apartamento, quem relatou e, opcionalmente, a prioridade.
    """

    field_order = ["apartamento", "nome_terceiro", "categoria", "descricao", "disponibilidade", "prioridade"]

    apartamento = forms.CharField(
        label="Apartamento", max_length=10,
        widget=forms.TextInput(attrs={"placeholder": "Ex.: B-202"}),
    )
    nome_terceiro = forms.CharField(
        label="Quem relatou", max_length=120,
        widget=forms.TextInput(attrs={"placeholder": "Ex.: Maria, faxineira do bloco B"}),
        error_messages={"required": "Informe quem relatou o problema."},
    )
    prioridade = forms.ChoiceField(
        label="Prioridade", required=False,
        choices=[("", "Sugerir pela regra da zeladoria")] + list(OrdemServico.PRIORIDADE_CHOICES),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.order_fields(self.field_order)
        self.fields["disponibilidade"].label = "Quando o zelador pode entrar?"

    def clean_apartamento(self):
        return apartamento_digitado(self.cleaned_data.get("apartamento", ""))

    def clean_nome_terceiro(self):
        return self.cleaned_data["nome_terceiro"].strip()


# ---------------------------------------------------------------------------
# Relatórios (RF18)
# ---------------------------------------------------------------------------
class PeriodoRelatorioForm(forms.Form):
    """Período do relatório (datas inclusive); padrão: os últimos 30 dias."""

    DIAS_PADRAO = 30
    MAXIMO_DIAS = 366

    inicio = forms.DateField(label="De", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    fim = forms.DateField(label="Até", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))

    @classmethod
    def periodo_padrao(cls):
        from django.utils import timezone

        hoje = timezone.localdate()
        return hoje - timedelta(days=cls.DIAS_PADRAO - 1), hoje

    def clean(self):
        dados = super().clean()
        inicio, fim = dados.get("inicio"), dados.get("fim")
        if inicio and fim:
            if fim < inicio:
                raise forms.ValidationError("A data final precisa ser igual ou posterior à inicial.")
            if (fim - inicio).days >= self.MAXIMO_DIAS:
                raise forms.ValidationError("Escolha um período de até um ano.")
        return dados

    def periodo(self):
        """(início, fim) válidos; se o formulário tiver erro, o período padrão."""
        if self.is_bound and self.is_valid():
            return self.cleaned_data["inicio"], self.cleaned_data["fim"]
        return self.periodo_padrao()
