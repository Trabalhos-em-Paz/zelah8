from django.contrib.auth import views as auth_views
from django.urls import path

from . import views
from .forms import LoginForm

urlpatterns = [
    path("", views.inicio, name="inicio"),
    # Autenticação (T04)
    path(
        "entrar/",
        auth_views.LoginView.as_view(
            authentication_form=LoginForm, redirect_authenticated_user=True
        ),
        name="login",
    ),
    path("sair/", auth_views.LogoutView.as_view(), name="logout"),
    path("cadastro/", views.cadastro, name="cadastro"),
    path("meu-apartamento/", views.meu_apartamento, name="meu_apartamento"),
    # Abertura de OS (T06)
    path("os/nova/", views.abrir_os, name="abrir_os"),
    # Acompanhamento das OS (T07)
    path("minhas-os/", views.minhas_os, name="minhas_os"),
    path("os/<str:protocolo>/", views.detalhe_os, name="detalhe_os"),
    # Painel da coordenação (T11)
    path("coordenacao/", views.painel_coordenacao, name="painel_coordenacao"),
    # Categorizar e atribuir (T12 — RF04, RF05)
    path("coordenacao/os/<str:protocolo>/categorizar/", views.categorizar_os, name="categorizar_os"),
    path("coordenacao/os/<str:protocolo>/atribuir/", views.atribuir_os, name="atribuir_os"),
    # Tela do zelador no celular (T16). Tudo sob /zelador/, que é o escopo do
    # service worker da T17: só essas páginas ficam disponíveis sem rede.
    path("zelador/", views.painel_zelador, name="painel_zelador"),
    path("zelador/os/<str:protocolo>/", views.detalhe_os_zelador, name="detalhe_os_zelador"),
]
