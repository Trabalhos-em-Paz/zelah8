"""
Testes das migrações de dados (correção do DEF-02).

    docker compose exec web python manage.py test zeladoria.tests.test_migracoes -v 2

O banco é levado de volta ao estado da migração 0006 (antes da correção),
recebe OS com os valores antigos e então é migrado para a 0007. Assim a
conversão é verificada no PostgreSQL de verdade, e não só em Python.

É um TransactionTestCase porque migrações alteram o esquema e não podem
rodar dentro da transação de um TestCase. ``serialized_rollback`` devolve,
ao fim, os dados criados pelas migrações (os 233 apartamentos da 0004).
"""
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class MigracaoDominiosLab03Tests(TransactionTestCase):
    serialized_rollback = True

    ANTES = [("zeladoria", "0006_usuario_celular")]
    DEPOIS = [("zeladoria", "0007_dominios_lab03")]

    def migrar(self, alvo):
        """Migra o banco de teste até ``alvo`` e devolve os models daquele estado."""
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(alvo)
        return executor.loader.project_state(alvo).apps

    def setUp(self):
        self.apps_antes = self.migrar(self.ANTES)

    def tearDown(self):
        # Volta o esquema para a última migração, para os testes seguintes.
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_valores_antigos_sao_convertidos(self):
        """CT-M27 (DEF-02, RF05, RF06, RF12): a migração 0007 converte categoria, prioridade e origem antigas.

        Passos: no esquema da 0006, gravar OS com ALVENARIA, PINTURA, URGENTE, WEB, TELEFONE e PRESENCIAL; migrar para a 0007.
        Esperado: ALVENARIA e PINTURA viram ESTRUTURAL, URGENTE vira IMEDIATA, origem com solicitante vira MORADOR e sem solicitante vira TERCEIRO; os demais valores não mudam.
        """
        Apartamento = self.apps_antes.get_model("zeladoria", "Apartamento")
        Usuario = self.apps_antes.get_model("zeladoria", "Usuario")
        OrdemServico = self.apps_antes.get_model("zeladoria", "OrdemServico")

        ap, _ = Apartamento.objects.get_or_create(bloco="A", numero="101")
        morador = Usuario.objects.create(
            nome="Morador", email="m@ga.ita.br", password="x", perfil="MORADOR", apartamento=ap
        )

        def os_antiga(protocolo, solicitante, origem, categoria, prioridade):
            OrdemServico.objects.create(
                protocolo=protocolo, apartamento=ap, solicitante=solicitante, origem=origem,
                categoria=categoria, prioridade=prioridade, status="RECEBIDO",
                descricao="Registro antigo", disponibilidade="Manhã",
            )

        os_antiga("H8-AAAAA2", morador, "WEB", "ALVENARIA", "URGENTE")
        os_antiga("H8-AAAAA3", None, "PRESENCIAL", "PINTURA", "BAIXA")
        os_antiga("H8-AAAAA4", morador, "TELEFONE", "HIDRAULICA", "MEDIA")
        os_antiga("H8-AAAAA5", None, "APP", "ELETRICA", "ALTA")

        apps_depois = self.migrar(self.DEPOIS)
        OrdemServicoNova = apps_depois.get_model("zeladoria", "OrdemServico")
        convertidas = {
            o.protocolo: (o.categoria, o.prioridade, o.origem)
            for o in OrdemServicoNova.objects.all()
        }
        self.assertEqual(convertidas, {
            "H8-AAAAA2": ("ESTRUTURAL", "IMEDIATA", "MORADOR"),
            "H8-AAAAA3": ("ESTRUTURAL", "BAIXA", "TERCEIRO"),
            "H8-AAAAA4": ("HIDRAULICA", "MEDIA", "MORADOR"),
            "H8-AAAAA5": ("ELETRICA", "ALTA", "TERCEIRO"),
        })
