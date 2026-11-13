"""
Cadastros base pelo Django Admin (T05 — RF17).

Acesso restrito ao perfil de coordenação (ver Usuario.is_staff).
"""
import re

from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import BaseUserCreationForm, UserChangeForm
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from .maquina_estados import MaquinaEstadosOS
from .models import Apartamento, HistoricoStatus, Material, MudancaApartamento, OrdemServico, Usuario
from .servicos import GeradorProtocolo, MoradiaService
from .validacoes import normalizar_celular

admin.site.site_header = "ZelaH8 — Coordenação"
admin.site.site_title = "ZelaH8"
admin.site.index_title = "Cadastros"


# ---------------------------------------------------------------------------
# Apartamentos (blocos são o campo "bloco" de cada apartamento)
# ---------------------------------------------------------------------------
@admin.register(Apartamento)
class ApartamentoAdmin(admin.ModelAdmin):
    list_display = ("__str__", "bloco", "numero", "restricao_financeira", "restricao_atualizada_em")
    list_filter = ("bloco", "restricao_financeira")
    # RF13: a coordenação marca e retira a restrição direto na lista.
    list_editable = ("restricao_financeira",)
    search_fields = ("bloco", "numero")
    ordering = ("bloco", "numero")
    readonly_fields = ("restricao_atualizada_em",)
    actions = ("marcar_restricao", "retirar_restricao")

    @admin.action(description="Marcar restrição financeira nas unidades selecionadas")
    def marcar_restricao(self, request, queryset):
        # update() não passa pelo save(): a data é gravada aqui (RF13).
        total = queryset.filter(restricao_financeira=False).update(
            restricao_financeira=True, restricao_atualizada_em=timezone.now())
        self.message_user(request, f"Restrição marcada em {total} unidade(s).")

    @admin.action(description="Retirar a restrição financeira das unidades selecionadas")
    def retirar_restricao(self, request, queryset):
        total = queryset.filter(restricao_financeira=True).update(
            restricao_financeira=False, restricao_atualizada_em=timezone.now())
        self.message_user(request, f"Restrição retirada de {total} unidade(s).")

    def get_search_results(self, request, queryset, search_term):
        """Aceita a busca no formato exibido na tela: "D-201", "d201" ou "D 2"."""
        achado = re.fullmatch(r"\s*([A-Za-z])\s*-?\s*(\d*)\s*", search_term or "")
        if achado:
            bloco, numero = achado.group(1).upper(), achado.group(2)
            return queryset.filter(bloco=bloco, numero__startswith=numero), False
        return super().get_search_results(request, queryset, search_term)


# ---------------------------------------------------------------------------
# Usuários
# ---------------------------------------------------------------------------
def link_whatsapp(usuario):
    """Botão que abre a conversa no WhatsApp (só a coordenação acessa o Admin)."""
    if not usuario or not usuario.celular:
        return "—"
    return format_html(
        '<a href="{}" target="_blank" rel="noopener">{}</a>',
        usuario.link_whatsapp, usuario.celular_formatado,
    )


class ValidacaoPerfilMixin:
    """Morador precisa de apartamento; zelador e coordenação não têm."""

    def clean(self):
        dados = super().clean()
        perfil = dados.get("perfil")
        apartamento = dados.get("apartamento")
        if perfil == Usuario.MORADOR and not apartamento:
            self.add_error("apartamento", "Morador precisa estar vinculado a um apartamento.")
        if perfil and perfil != Usuario.MORADOR and apartamento:
            self.add_error("apartamento", "Apenas moradores são vinculados a apartamento.")
        return dados

    def clean_celular(self):
        celular = self.cleaned_data.get("celular", "").strip()
        return normalizar_celular(celular) if celular else ""

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        existentes = Usuario.objects.filter(email__iexact=email)
        if self.instance.pk:
            existentes = existentes.exclude(pk=self.instance.pk)
        if existentes.exists():
            raise forms.ValidationError("Já existe um usuário com este e-mail.")
        return email


class UsuarioCriacaoForm(ValidacaoPerfilMixin, BaseUserCreationForm):
    class Meta:
        model = Usuario
        fields = ("nome", "email", "celular", "perfil", "apartamento")


class UsuarioAlteracaoForm(ValidacaoPerfilMixin, UserChangeForm):
    class Meta:
        model = Usuario
        fields = ("nome", "email", "password", "celular", "perfil", "apartamento", "ativo")


class MudancaApartamentoInline(admin.TabularInline):
    model = MudancaApartamento
    fk_name = "usuario"
    extra = 0
    can_delete = False
    fields = ("apartamento_anterior", "apartamento_novo", "alterado_por", "alterado_em")
    readonly_fields = fields
    verbose_name_plural = "Mudanças de apartamento"

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    form = UsuarioAlteracaoForm
    add_form = UsuarioCriacaoForm

    list_display = ("nome", "email", "whatsapp", "perfil", "apartamento", "ativo")
    list_filter = ("perfil", "ativo")
    search_fields = ("nome", "email", "apartamento__bloco", "apartamento__numero")
    ordering = ("nome",)
    filter_horizontal = ()
    readonly_fields = ("last_login", "whatsapp")
    # Busca por bloco/número em vez de uma lista com mais de 200 apartamentos.
    autocomplete_fields = ("apartamento",)
    inlines = (MudancaApartamentoInline,)

    def get_inlines(self, request, obj):
        # O histórico de mudanças só faz sentido para um usuário que já existe.
        return self.inlines if obj else ()

    @admin.display(description="WhatsApp")
    def whatsapp(self, obj):
        return link_whatsapp(obj)

    def save_model(self, request, obj, form, change):
        """Troca de apartamento feita pela coordenação também fica registrada."""
        if change and "apartamento" in form.changed_data and obj.apartamento_id:
            novo = obj.apartamento
            obj.apartamento = Usuario.objects.get(pk=obj.pk).apartamento
            super().save_model(request, obj, form, change)
            MoradiaService.trocar_apartamento(obj, novo, autor=request.user)
            return
        super().save_model(request, obj, form, change)

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Dados pessoais", {"fields": ("nome", "celular", "whatsapp", "perfil", "apartamento")}),
        ("Situação", {"fields": ("ativo", "last_login")}),
    )
    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": ("nome", "email", "celular", "perfil", "apartamento", "password1", "password2"),
        }),
    )


# ---------------------------------------------------------------------------
# Materiais
# ---------------------------------------------------------------------------
@admin.register(Material)
class MaterialAdmin(admin.ModelAdmin):
    list_display = ("nome", "unidade_medida", "em_falta")
    list_filter = ("em_falta",)
    list_editable = ("em_falta",)
    search_fields = ("nome",)
    ordering = ("nome",)


# ---------------------------------------------------------------------------
# Ordens de serviço (T07): protocolo gerado automaticamente
# ---------------------------------------------------------------------------
class HistoricoStatusInline(admin.TabularInline):
    model = HistoricoStatus
    extra = 0
    can_delete = False
    fields = ("status_anterior", "status_novo", "alterado_por", "alterado_em")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(OrdemServico)
class OrdemServicoAdmin(admin.ModelAdmin):
    """
    Consulta e correção de dados da OS pelo Admin.

    Correção do DEF-05 (encontrado na T13): antes, o Admin aceitava trocar o
    status para qualquer valor, sem passar pela máquina de estados e sem
    preencher a data de conclusão. Agora os campos do fluxo (status, zelador,
    conclusão e recusa) são somente leitura aqui; categorizar, atribuir,
    recusar e concluir são feitos na tela da OS, que usa o
    OrdemServicoService (RF07). Na criação, a OS nasce sempre RECEBIDO.
    """

    # Campos que só mudam pelo OrdemServicoService (ciclo de status, RF07).
    CAMPOS_DO_FLUXO = ("status", "zelador", "concluida_em", "motivo_recusa", "orientacao")

    list_display = ("protocolo", "apartamento", "categoria", "prioridade", "status", "zelador", "contato_solicitante", "aberta_em")
    list_filter = ("status", "categoria", "prioridade", "apartamento__bloco")
    search_fields = ("protocolo", "descricao", "apartamento__bloco", "apartamento__numero")
    ordering = ("-aberta_em",)
    autocomplete_fields = ("apartamento",)
    inlines = (HistoricoStatusInline,)

    def get_readonly_fields(self, request, obj=None):
        base = ("protocolo", "aberta_em", "contato_solicitante", "gerenciar")
        return base + self.CAMPOS_DO_FLUXO if obj else base

    def get_exclude(self, request, obj=None):
        # Na criação não há status nem zelador para escolher: a OS nasce RECEBIDO.
        return self.CAMPOS_DO_FLUXO if obj is None else ()

    @admin.display(description="Contato do solicitante")
    def contato_solicitante(self, obj):
        return link_whatsapp(obj.solicitante) if obj and obj.solicitante_id else "—"

    @admin.display(description="Atendimento")
    def gerenciar(self, obj):
        """Atalho para a tela da OS, onde ficam as ações do ciclo de status."""
        if not obj or not obj.pk:
            return "Disponível depois de salvar."
        return format_html(
            '<a href="{}">Abrir a OS para categorizar, atribuir, recusar ou concluir</a>',
            reverse("detalhe_os", args=[obj.protocolo]),
        )

    def save_model(self, request, obj, form, change):
        """Na criação, gera o protocolo e grava o primeiro registro do histórico (RF02, RF07)."""
        if change:
            # Os campos do fluxo são somente leitura: o status não muda por aqui.
            super().save_model(request, obj, form, change)
            return
        obj.protocolo = GeradorProtocolo.gerar()
        obj.status = MaquinaEstadosOS.ESTADO_INICIAL
        obj.zelador = None
        super().save_model(request, obj, form, change)
        HistoricoStatus.objects.create(
            ordem_servico=obj,
            alterado_por=request.user,
            status_anterior=None,
            status_novo=obj.status,
        )


@admin.register(MudancaApartamento)
class MudancaApartamentoAdmin(admin.ModelAdmin):
    """Consulta de quem mudou de apartamento e quando (somente leitura)."""

    list_display = ("usuario", "apartamento_anterior", "apartamento_novo", "alterado_por", "alterado_em")
    list_filter = ("apartamento_novo__bloco",)
    search_fields = ("usuario__nome", "usuario__email")
    date_hierarchy = "alterado_em"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
