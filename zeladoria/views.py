from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from .autorizacao import perfil_requerido
from .forms import CadastroMoradorForm
from .models import OrdemServico, Usuario
from .servicos import PoliticaAcesso


@login_required
def inicio(request):
    """Página inicial de cada perfil após o login."""
    if request.user.eh_morador:
        return redirect("minhas_os")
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
