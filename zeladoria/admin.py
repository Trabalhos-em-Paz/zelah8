"""
Cadastros base pelo Django Admin (T05 — RF17).

Acesso restrito ao perfil de coordenação (ver Usuario.is_staff).
"""
from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import BaseUserCreationForm, UserChangeForm

from .models import Apartamento, Material, Usuario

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
