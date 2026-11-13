from django.contrib.auth import views as auth_views
from django.urls import path, re_path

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
    # OS relatada por terceiro (RF12 — incremento 3). O endereço não contém
    # "/os/nova/", que é a abertura pelo morador.
    path("coordenacao/nova-os/", views.nova_os_terceiro, name="nova_os_terceiro"),
    # Categorizar e atribuir (T12 — RF04, RF05)
    path("coordenacao/os/<str:protocolo>/categorizar/", views.categorizar_os, name="categorizar_os"),
    path("coordenacao/os/<str:protocolo>/atribuir/", views.atribuir_os, name="atribuir_os"),
    # Priorizar (RF06 — incremento 2)
    path("coordenacao/os/<str:protocolo>/priorizar/", views.priorizar_os, name="priorizar_os"),
    # Recusar serviço não atendido (RF11 — incremento 2)
    path("coordenacao/os/<str:protocolo>/recusar/", views.recusar_os, name="recusar_os"),
    # Relatórios (RF18 — incremento 3)
    path("coordenacao/relatorios/", views.relatorios, name="relatorios"),
    # Materiais em falta e consumo (RF15, RF16 — incremento 2)
    path("coordenacao/materiais/", views.materiais, name="materiais"),
    path("coordenacao/materiais/<int:material_id>/reposto/", views.material_reposto, name="material_reposto"),
    # Apartamentos: histórico de OS (RF14) e restrição financeira (RF13)
    path("coordenacao/apartamentos/", views.apartamentos, name="apartamentos"),
    re_path(r"^coordenacao/apartamentos/(?P<bloco>[A-Za-z])-(?P<numero>\d{1,4})/$",
            views.historico_apartamento, name="historico_apartamento"),
    re_path(r"^coordenacao/apartamentos/(?P<bloco>[A-Za-z])-(?P<numero>\d{1,4})/restricao/$",
            views.definir_restricao, name="definir_restricao"),
    # Tela do zelador no celular (T16). Tudo sob /zelador/, que é o escopo do
    # service worker da T17: só essas páginas ficam disponíveis sem rede.
    path("zelador/", views.painel_zelador, name="painel_zelador"),
    path("zelador/os/<str:protocolo>/", views.detalhe_os_zelador, name="detalhe_os_zelador"),
    # Funcionamento sem rede (T17 — RNF03): service worker, manifesto e
    # página de reserva. Antes de "zelador/os/..." não há conflito: são fixos.
    path("zelador/sw.js", views.service_worker, name="service_worker"),
    path("zelador/manifest.webmanifest", views.manifesto, name="manifesto"),
    path("zelador/offline/", views.offline_zelador, name="offline_zelador"),
    # Ações de atendimento sobre a OS (zelador atribuído ou coordenação).
    # Aceitam a chave de idempotência enviada pela fila offline.
    path("os/<str:protocolo>/concluir/", views.concluir_os, name="concluir_os"),
    path("os/<str:protocolo>/observacoes/", views.adicionar_observacao, name="adicionar_observacao"),
    path("os/<str:protocolo>/consumo/", views.registrar_consumo, name="registrar_consumo"),
    path("os/<str:protocolo>/falta-material/", views.sinalizar_falta, name="sinalizar_falta"),
    path("os/<str:protocolo>/retomar/", views.retomar_os, name="retomar_os"),
    # Páginas de orientação (T24), públicas.
    path("ajuda/", views.ajuda, name="ajuda"),
    path("ajuda/morador/", views.ajuda_morador, name="ajuda_morador"),
    path("ajuda/equipe/", views.ajuda_equipe, name="ajuda_equipe"),
    # Verificação de saúde para a hospedagem e o pós-deploy (T08 — RNF06).
    path("saude/", views.saude, name="saude"),
]
