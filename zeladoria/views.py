from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from .forms import CadastroMoradorForm


@login_required
def inicio(request):
    """Página inicial de cada perfil após o login."""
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
