"""
Dados que todas as páginas precisam (context processors do Django).
"""


def notificacoes(request):
    """
    Notifica a coordenação dos avisos de falta de material em aberto (RF16):
    o número aparece no menu e no painel. Só uma contagem, e só para a
    coordenação; os outros perfis não recebem nada.
    """
    usuario = getattr(request, "user", None)
    if not (usuario and usuario.is_authenticated and getattr(usuario, "eh_coordenacao", False)):
        return {}
    from .models import AlertaFaltaMaterial

    return {"alertas_material_abertos": AlertaFaltaMaterial.objects.filter(resolvido_em__isnull=True).count()}
