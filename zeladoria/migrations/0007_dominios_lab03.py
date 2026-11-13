# Correção do DEF-02 (Plano de Testes, Lab 05): os valores das enumerações
# passam a ser os do modelo de domínio do Relatório Descritivo (Lab 03).
#
# Conversão dos registros já gravados:
#   categoria  ALVENARIA, PINTURA          -> ESTRUTURAL (obra civil: parede,
#                                             teto, piso e pintura)
#   prioridade URGENTE                     -> IMEDIATA
#   origem     APP, WEB, PRESENCIAL, TELEFONE
#              com solicitante cadastrado  -> MORADOR
#              sem solicitante             -> TERCEIRO
#
# A conversão roda antes das restrições CHECK do DEF-01 (migração 0008),
# senão o banco recusaria os valores antigos.

from django.db import migrations, models

# Valores antigos -> valores do Lab 03. Os demais valores não mudam.
CATEGORIAS = {"ALVENARIA": "ESTRUTURAL", "PINTURA": "ESTRUTURAL"}
PRIORIDADES = {"URGENTE": "IMEDIATA"}
ORIGENS_NOVAS = ("MORADOR", "TERCEIRO")


def converter(apps, schema_editor):
    """Atualiza em lote as OS gravadas com os valores antigos."""
    OrdemServico = apps.get_model("zeladoria", "OrdemServico")
    for antigo, novo in CATEGORIAS.items():
        OrdemServico.objects.filter(categoria=antigo).update(categoria=novo)
    for antigo, novo in PRIORIDADES.items():
        OrdemServico.objects.filter(prioridade=antigo).update(prioridade=novo)
    antigas = OrdemServico.objects.exclude(origem__in=ORIGENS_NOVAS)
    # Quem tem conta no sistema é morador; sem solicitante, foi um terceiro (RF12).
    antigas.filter(solicitante__isnull=False).update(origem="MORADOR")
    antigas.filter(solicitante__isnull=True).update(origem="TERCEIRO")


def desfazer(apps, schema_editor):
    """Volta para os valores antigos (aproximação: a conversão perde detalhe)."""
    OrdemServico = apps.get_model("zeladoria", "OrdemServico")
    OrdemServico.objects.filter(categoria="ESTRUTURAL").update(categoria="ALVENARIA")
    OrdemServico.objects.filter(categoria="INSTALACAO").update(categoria="OUTROS")
    OrdemServico.objects.filter(prioridade="IMEDIATA").update(prioridade="URGENTE")
    OrdemServico.objects.filter(origem="MORADOR").update(origem="WEB")
    OrdemServico.objects.filter(origem="TERCEIRO").update(origem="PRESENCIAL")


class Migration(migrations.Migration):

    dependencies = [
        ("zeladoria", "0006_usuario_celular"),
    ]

    operations = [
        migrations.RunPython(converter, desfazer),
        migrations.AlterField(
            model_name="ordemservico",
            name="categoria",
            field=models.CharField(
                choices=[
                    ("ESTRUTURAL", "Estrutural"),
                    ("INSTALACAO", "Instalação"),
                    ("HIDRAULICA", "Hidráulica"),
                    ("ELETRICA", "Elétrica"),
                    ("OUTROS", "Outros"),
                ],
                max_length=15,
            ),
        ),
        migrations.AlterField(
            model_name="ordemservico",
            name="origem",
            field=models.CharField(
                choices=[("MORADOR", "Morador"), ("TERCEIRO", "Terceiro")],
                max_length=10,
            ),
        ),
        migrations.AlterField(
            model_name="ordemservico",
            name="prioridade",
            field=models.CharField(
                choices=[
                    ("IMEDIATA", "Imediata"),
                    ("ALTA", "Alta"),
                    ("MEDIA", "Média"),
                    ("BAIXA", "Baixa"),
                ],
                max_length=10,
            ),
        ),
        migrations.AlterField(
            model_name="ordemservico",
            name="status",
            field=models.CharField(
                choices=[
                    ("RECEBIDO", "Recebido"),
                    ("AGUARDANDO_ANALISE", "Aguardando análise"),
                    ("EM_ANDAMENTO", "Em andamento"),
                    ("AGUARDANDO_MATERIAL", "Aguardando material"),
                    ("CONCLUIDO", "Concluído"),
                    ("RECUSADO", "Recusado"),
                ],
                db_index=True,
                max_length=22,
            ),
        ),
    ]
