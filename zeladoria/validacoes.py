"""Validações reutilizadas por formulários e pelo Admin."""
import re

from django.core.exceptions import ValidationError

# DDDs válidos no Brasil (Anatel).
DDDS_VALIDOS = {
    11, 12, 13, 14, 15, 16, 17, 18, 19, 21, 22, 24, 27, 28,
    31, 32, 33, 34, 35, 37, 38, 41, 42, 43, 44, 45, 46, 47, 48, 49,
    51, 53, 54, 55, 61, 62, 63, 64, 65, 66, 67, 68, 69,
    71, 73, 74, 75, 77, 79, 81, 82, 83, 84, 85, 86, 87, 88, 89,
    91, 92, 93, 94, 95, 96, 97, 98, 99,
}

MENSAGEM_CELULAR = "Informe um celular com DDD, por exemplo (12) 99999-9999."


def normalizar_celular(valor):
    """
    Recebe o celular como a pessoa digitou e devolve no formato +55DDDNÚMERO.
    Aceita "(12) 99999-9999", "12999999999", "+55 12 99999-9999" etc.
    Levanta ValidationError se não for um celular brasileiro válido.
    """
    if re.search(r"[A-Za-z]", valor or ""):
        raise ValidationError(MENSAGEM_CELULAR)
    digitos = re.sub(r"\D", "", valor or "")
    if len(digitos) == 13 and digitos.startswith("55"):
        digitos = digitos[2:]
    if len(digitos) != 11:
        raise ValidationError(MENSAGEM_CELULAR)
    ddd, numero = int(digitos[:2]), digitos[2:]
    if ddd not in DDDS_VALIDOS or not numero.startswith("9"):
        raise ValidationError(MENSAGEM_CELULAR)
    return f"+55{digitos}"


def formatar_celular(celular):
    """+5512999999999 -> (12) 99999-9999, para exibir."""
    if not celular or not celular.startswith("+55") or len(celular) != 14:
        return celular or ""
    d = celular[3:]
    return f"({d[:2]}) {d[2:7]}-{d[7:]}"
