"""Tags de template do ZelaH8."""
import uuid

from django import template

register = template.Library()


@register.simple_tag
def nova_chave():
    """
    Chave de idempotência para um formulário de ação (RNF03, T17).

    Cada carga da página gera chaves novas; a fila offline do zelador troca a
    chave depois de cada envio. Uso: <input type="hidden" name="chave" value="{% nova_chave %}">
    """
    return uuid.uuid4()
