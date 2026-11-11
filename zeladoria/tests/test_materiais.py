"""
Testes do consumo (RF15) e da falta de material (RF16) — incremento 2.

    docker compose exec web python manage.py test zeladoria.tests.test_materiais -v 2
"""
from decimal import Decimal

from django.urls import reverse

from zeladoria.dominio import StatusOS
from zeladoria.models import ConsumoMaterial, Material
from zeladoria.servicos import OrdemServicoService

from .base import CenarioTestCase


class MateriaisTestCase(CenarioTestCase):
    JSON = {"HTTP_ACCEPT": "application/json"}

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.lampada = Material.objects.create(nome="Lâmpada LED 9 W", unidade_medida="un")
        cls.tomada = Material.objects.create(nome="Tomada 10 A", unidade_medida="un")

    def setUp(self):
        self.os_ = self.abrir_os_para(self.ana, categoria="ELETRICA", descricao="A lâmpada do quarto queimou.")
        OrdemServicoService.categorizar(self.os_, "ELETRICA", self.ivonete)
        OrdemServicoService.atribuir(self.os_, self.ze, self.ivonete)

    def recarregar(self):
        self.os_.refresh_from_db()
        return self.os_


class ConsumoTests(MateriaisTestCase):
    def consumir(self, quantidade, material=None, usuario=None, **extra):
        if usuario:
            self.entrar(usuario)
        dados = {"material": (material or self.lampada).pk, "quantidade": quantidade}
        dados.update(extra.pop("dados", {}))
        return self.client.post(reverse("registrar_consumo", args=[self.os_.protocolo]), dados, **extra)

    def test_zelador_registra_e_quantidades_somam(self):
        """CT-C01 (RF15): o zelador registra o material usado; o mesmo material registrado de novo soma a quantidade.

        Passos: o José registra 2 lâmpadas e depois 1,5 (com vírgula); a coordenação abre a OS.
        Esperado: um único registro de 3,50 un de Lâmpada LED 9 W (par OS-material único), de autoria do José, visível para a coordenação.
        """
        resp = self.consumir("2", usuario=self.ze, follow=True)
        self.assertContains(resp, "Registrado: 2 un de Lâmpada LED 9 W.")
        self.consumir("1,5")
        consumo = ConsumoMaterial.objects.get()
        self.assertEqual((consumo.quantidade, consumo.registrado_por), (Decimal("3.50"), self.ze))
        self.entrar(self.ivonete)
        resp = self.client.get(reverse("detalhe_os", args=[self.os_.protocolo]))
        self.assertContains(resp, "3,50 un</strong> de Lâmpada LED 9 W")

    def test_validacao_status_e_permissao(self):
        """CT-C02 (RF15, RNF05): quantidade inválida, OS sem atendimento iniciado, outro zelador e morador são recusados.

        Passos: registrar 0, -1, "abc" e 10000; registrar numa OS ainda em análise; o Carlos e a Ana tentam registrar na OS do José.
        Esperado: nada é gravado; a OS em análise explica que o atendimento precisa ter começado; 404 para o Carlos e 403 para a Ana.
        """
        self.entrar(self.ze)
        for valor in ("0", "-1", "abc", "10000"):
            with self.subTest(quantidade=valor):
                self.consumir(valor)
        self.assertFalse(ConsumoMaterial.objects.exists())

        em_analise = self.abrir_os_para(self.bruno)
        OrdemServicoService.categorizar(em_analise, "HIDRAULICA", self.ivonete)
        self.entrar(self.ivonete)
        resp = self.client.post(reverse("registrar_consumo", args=[em_analise.protocolo]),
                                {"material": self.lampada.pk, "quantidade": "1"}, follow=True)
        self.assertContains(resp, "depois que o atendimento da OS começar")
        self.assertEqual(self.consumir("1", usuario=self.carlos).status_code, 404)
        self.assertEqual(self.consumir("1", usuario=self.ana, **self.JSON).status_code, 403)
        self.assertFalse(ConsumoMaterial.objects.exists())

    def test_reenvio_pela_fila_conta_uma_vez(self):
        """CT-C03 (RF15, RNF03): o registro de material reenviado pela fila com a mesma chave é somado uma única vez; depois do check ainda é possível registrar.

        Passos: o José conclui a OS e envia por JSON 3 lâmpadas duas vezes com a mesma chave.
        Esperado: duas respostas 200 (a segunda com repetido=true) e quantidade 3, não 6.
        """
        OrdemServicoService.concluir(self.os_, self.ze)
        chave = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
        for _ in range(2):
            resp = self.consumir("3", usuario=self.ze, dados={"chave": chave}, **self.JSON)
            self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["repetido"])
        self.assertEqual(ConsumoMaterial.objects.get().quantidade, Decimal("3.00"))
        self.assertEqual(self.recarregar().status, StatusOS.CONCLUIDO)
