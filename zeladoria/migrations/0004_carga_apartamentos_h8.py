# Carga dos apartamentos existentes no alojamento H8 (233 unidades),
# conforme a lista informada pela equipe em 28/10/2026.
# Idempotente: apartamentos já cadastrados não são duplicados.
# Novos apartamentos passam a ser cadastrados pela coordenação no Admin.

from django.db import migrations

FAIXAS_POR_BLOCO = {
    "A": [(101, 142)],
    "B": [(201, 241)],
    "C": [(301, 330)],
    "D": [(101, 108), (201, 208)],
    "E": [(101, 108), (201, 208)],
    "F": [(101, 108), (201, 208), (301, 308)],
    "G": [(101, 108), (201, 208), (301, 308)],
    "H": [(101, 110), (201, 210)],
    "I": [(101, 110), (201, 210)],
}


def apartamentos_h8():
    for bloco, faixas in FAIXAS_POR_BLOCO.items():
        for inicio, fim in faixas:
            for numero in range(inicio, fim + 1):
                yield bloco, str(numero)


def carregar(apps, schema_editor):
    Apartamento = apps.get_model("zeladoria", "Apartamento")
    for bloco, numero in apartamentos_h8():
        Apartamento.objects.get_or_create(bloco=bloco, numero=numero)


class Migration(migrations.Migration):

    dependencies = [
        ("zeladoria", "0003_apartamento_blocos"),
    ]

    operations = [
        # Reverter não apaga os apartamentos: eles podem ter moradores e OS.
        migrations.RunPython(carregar, migrations.RunPython.noop),
    ]
