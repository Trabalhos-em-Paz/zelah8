"""
Autorização por perfil (RF17, RNF04, RNF05).

A verificação é feita no servidor: uma página restrita devolve 403 para
perfis não autorizados, mesmo que o usuário digite a URL diretamente.
"""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse


def perfil_requerido(*perfis):
    """Exige usuário autenticado e com um dos perfis informados."""

    def decorador(view):
        @wraps(view)
        @login_required
        def _view(request, *args, **kwargs):
            if request.user.perfil not in perfis:
                raise PermissionDenied("Seu perfil não tem acesso a esta página.")
            return view(request, *args, **kwargs)

        return _view

    return decorador


def login_requerido_json(view):
    """
    Como o login_required, mas para as ações que a fila offline envia por
    fetch (T17): sem sessão, responde 401 em JSON em vez de redirecionar para
    a página de login. Assim a fila sabe que deve guardar o envio e pedir um
    novo login, em vez de confundir a página de login com uma resposta de
    sucesso. Pelo navegador comum, redireciona normalmente.
    """

    @wraps(view)
    def _view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            if "application/json" in request.headers.get("Accept", ""):
                return JsonResponse(
                    {"ok": False, "erro": "Sua sessão expirou. Entre de novo para enviar as pendências."},
                    status=401,
                )
            return redirect_to_login(request.get_full_path())
        return view(request, *args, **kwargs)

    return _view
