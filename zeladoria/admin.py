"""
Cadastros base pelo Django Admin (T05 — RF17).

Acesso restrito ao perfil de coordenação (ver Usuario.is_staff).
"""
import re

from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import BaseUserCreationForm, UserChangeForm

from .models import Apartamento, HistoricoStatus, Material, MudancaApartamento, OrdemServico, Usuario
from .servicos import GeradorProtocolo, MoradiaService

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
    search_fields = ("bloco", "numero")
    ordering = ("bloco", "numero")
    readonly_fields = ("restricao_atualizada_em",)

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
        fields = ("nome", "email", "perfil", "apartamento")


class UsuarioAlteracaoForm(ValidacaoPerfilMixin, UserChangeForm):
    class Meta:
        model = Usuario
        fields = ("nome", "email", "password", "perfil", "apartamento", "ativo")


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

    list_display = ("nome", "email", "perfil", "apartamento", "ativo")
    list_filter = ("perfil", "ativo")
    search_fields = ("nome", "email", "apartamento__bloco", "apartamento__numero")
    ordering = ("nome",)
    filter_horizontal = ()
    readonly_fields = ("last_login",)
    # Busca por bloco/número em vez de uma lista com mais de 200 apartamentos.
    autocomplete_fields = ("apartamento",)
    inlines = (MudancaApartamentoInline,)

    def get_inlines(self, request, obj):
        # O histórico de mudanças só faz sentido para um usuário que já existe.
        return self.inlines if obj else ()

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
        ("Dados pessoais", {"fields": ("nome", "perfil", "apartamento")}),
        ("Situação", {"fields": ("ativo", "last_login")}),
    )
    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": ("nome", "email", "perfil", "apartamento", "password1", "password2"),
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
    list_display = ("protocolo", "apartamento", "categoria", "prioridade", "status", "zelador", "aberta_em")
    list_filter = ("status", "categoria", "prioridade", "apartamento__bloco")
    search_fields = ("protocolo", "descricao", "apartamento__bloco", "apartamento__numero")
    ordering = ("-aberta_em",)
    readonly_fields = ("protocolo", "aberta_em")
    autocomplete_fields = ("apartamento",)
    inlines = (HistoricoStatusInline,)


    def save_model(self, request, obj, form, change):
        """Gera o protocolo na criação e registra no histórico toda mudança de status (RF07)."""
        status_anterior = None
        if change:
            status_anterior = OrdemServico.objects.get(pk=obj.pk).status
        else:
            obj.protocolo = GeradorProtocolo.gerar()
        super().save_model(request, obj, form, change)
        if not change or status_anterior != obj.status:
            HistoricoStatus.objects.create(
                ordem_servico=obj,
                alterado_por=request.user,
                status_anterior=status_anterior,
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
