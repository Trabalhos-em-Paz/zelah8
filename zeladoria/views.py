from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render

from .autorizacao import perfil_requerido
from .forms import AberturaOSForm, CadastroMoradorForm, FiltroPainelForm, MudancaApartamentoForm
from .models import OrdemServico, Usuario
from .servicos import MoradiaService, OrdemServicoService, PoliticaAcesso


@login_required
def inicio(request):
    """Página inicial de cada perfil após o login."""
    if request.user.eh_morador:
        return redirect("minhas_os")
    if request.user.eh_coordenacao:
        return redirect("painel_coordenacao")
    return render(request, "zeladoria/inicio.html")


def cadastro(request):
    """Cadastro do morador (RF17). Ao concluir, o morador já entra logado."""
    if request.user.is_authenticated:
        return redirect("inicio")
    if request.method == "POST":
        form = CadastroMoradorForm(request.POST)
        if form.is_valid():
            usuario = form.save()
            login(request, usuario)
            messages.success(request, "Conta criada. Bem-vindo ao ZelaH8!")
            return redirect("inicio")
    else:
        form = CadastroMoradorForm()
    return render(request, "zeladoria/cadastro.html", {"form": form})


# ---------------------------------------------------------------------------
# Acompanhamento das OS (T07 — RF02, RNF05)
# ---------------------------------------------------------------------------
@perfil_requerido(Usuario.MORADOR)
def minhas_os(request):
    """Lista as OS abertas pelo morador, da mais recente para a mais antiga."""
    ordens = PoliticaAcesso.os_visiveis_para(request.user).order_by("-aberta_em")
    return render(request, "zeladoria/minhas_os.html", {"ordens": ordens})


@login_required
def detalhe_os(request, protocolo):
    """
    Situação e histórico de uma OS. A busca passa pela PoliticaAcesso:
    uma OS que o usuário não pode ver responde 404, como se não existisse.
    """
    os_ = get_object_or_404(PoliticaAcesso.os_visiveis_para(request.user), protocolo=protocolo)
    nomes_status = dict(OrdemServico.STATUS_CHOICES)
    historico = [
        {
            "status": nomes_status.get(h.status_novo, h.status_novo),
            "quando": h.alterado_em,
        }
        for h in os_.historicos.order_by("alterado_em", "id")
    ]
    return render(request, "zeladoria/detalhe_os.html", {"os": os_, "historico": historico})



# ---------------------------------------------------------------------------
# Abertura de OS (T06 — RF01)
# ---------------------------------------------------------------------------
@perfil_requerido(Usuario.MORADOR)
def abrir_os(request):
    if request.user.apartamento_id is None:
        messages.error(request, "Sua conta não está vinculada a um apartamento. Procure a coordenação.")
        return redirect("minhas_os")
    if request.method == "POST":
        form = AberturaOSForm(request.POST)
        if form.is_valid():
            os_ = OrdemServicoService.abrir_os(form.cleaned_data, request.user)
            messages.success(request, f"OS aberta. Guarde o protocolo {os_.protocolo} para acompanhar.")
            return redirect("detalhe_os", protocolo=os_.protocolo)
    else:
        form = AberturaOSForm()
    return render(request, "zeladoria/abrir_os.html", {"form": form})



# ---------------------------------------------------------------------------
# Troca de apartamento pelo morador
# ---------------------------------------------------------------------------
@perfil_requerido(Usuario.MORADOR)
def meu_apartamento(request):
    if request.method == "POST":
        form = MudancaApartamentoForm(request.user, request.POST)
        if form.is_valid():
            novo = form.cleaned_data["apartamento"]
            MoradiaService.trocar_apartamento(request.user, novo, autor=request.user)
            messages.success(
                request,
                f"Apartamento atualizado para {novo}. As OS que você já abriu continuam em Minhas OS.",
            )
            return redirect("minhas_os")
    else:
        form = MudancaApartamentoForm(request.user)
    mudancas = request.user.mudancas_apartamento.select_related("apartamento_anterior", "apartamento_novo")[:5]
    return render(request, "zeladoria/meu_apartamento.html", {"form": form, "mudancas": mudancas})



# ---------------------------------------------------------------------------
# Painel da coordenação (T11 — RF03)
# ---------------------------------------------------------------------------
OS_POR_PAGINA = 20


@perfil_requerido(Usuario.COORDENACAO)
def painel_coordenacao(request):
    """
    Todas as OS, da mais recente para a mais antiga, com busca e filtros por
    status, categoria, bloco/apartamento e zelador. A consulta passa pela
    PoliticaAcesso, como as demais telas (RNF05).
    """
    form = FiltroPainelForm(request.GET or None)
    visiveis = PoliticaAcesso.os_visiveis_para(request.user)
    filtradas = form.filtrar(visiveis) if form.is_bound else visiveis

    # Contagem por status com os demais filtros aplicados (o de status não),
    # para mostrar o tamanho de cada fila.
    sem_status = request.GET.copy()
    sem_status.pop("status", None)
    sem_status.pop("pagina", None)
    form_contagem = FiltroPainelForm(sem_status or None)
    base_contagem = form_contagem.filtrar(visiveis) if form_contagem.is_bound else visiveis
    nomes = dict(OrdemServico.STATUS_CHOICES)
    contagem = [
        {"codigo": c, "nome": nomes[c], "total": n}
        for c, n in base_contagem.contagem_por_status().items()
    ]

    pagina = Paginator(filtradas.order_by("-aberta_em", "-id"), OS_POR_PAGINA).get_page(request.GET.get("pagina"))
    parametros = request.GET.copy()
    parametros.pop("pagina", None)
    return render(request, "zeladoria/painel_coordenacao.html", {
        "form": form,
        "pagina": pagina,
        "contagem": contagem,
        "total": pagina.paginator.count,
        "parametros": parametros.urlencode(),
        "sem_status": sem_status.urlencode(),
    })
