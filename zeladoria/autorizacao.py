"""
Autorização por perfil (RF17, RNF04, RNF05).

A verificação é feita no servidor: uma página restrita devolve 403 para
perfis não autorizados, mesmo que o usuário digite a URL diretamente.
"""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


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
