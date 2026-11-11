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


class FaltaDeMaterialTests(MateriaisTestCase):
    """RF16 — sinalizar item em falta, notificar a coordenação e retomar."""

    def avisar(self, material=None, usuario=None, observacao="", **extra):
        if usuario:
            self.entrar(usuario)
        dados = {"material": (material or self.tomada).pk, "observacao": observacao}
        dados.update(extra.pop("dados", {}))
        return self.client.post(reverse("sinalizar_falta", args=[self.os_.protocolo]), dados, **extra)

    def test_aviso_de_falta_chega_a_coordenacao(self):
        """CT-C04 (RF16, RF07, RF10): o zelador avisa a falta; a OS passa a aguardar material e a coordenação é notificada no menu, no painel e na página de materiais.

        Passos: o José avisa a falta de tomada com um comentário; a Ivonete abre o painel e a página de materiais; o José abre a lista dele.
        Esperado: OS AGUARDANDO_MATERIAL, alerta aberto, tomada marcada em falta e o comentário vira observação; contador 1 no menu, faixa no painel e a OS listada sob "Tomada 10 A"; o cartão do José mostra "Aguardando: Tomada 10 A".
        """
        resp = self.avisar(usuario=self.ze, observacao="Preciso de 1 unidade de 20 A.", follow=True)
        self.assertContains(resp, "Falta de Tomada 10 A avisada à coordenação.")
        os_ = self.recarregar()
        self.assertEqual(os_.status, StatusOS.AGUARDANDO_MATERIAL)
        self.assertEqual(os_.alertas_falta.filter(resolvido_em__isnull=True).count(), 1)
        self.assertTrue(Material.objects.get(pk=self.tomada.pk).em_falta)
        self.assertEqual(os_.observacoes.get().texto, "Preciso de 1 unidade de 20 A.")
        self.assertContains(self.client.get(reverse("painel_zelador")), "Aguardando: Tomada 10 A")

        self.entrar(self.ivonete)
        painel = self.client.get(reverse("painel_coordenacao"))
        self.assertEqual(painel.context["alertas_material_abertos"], 1)
        self.assertContains(painel, "1 aviso de falta de material aguardando compra")
        self.assertContains(painel, "<span class=\"contador\"", count=1)
        pagina = self.client.get(reverse("materiais"))
        self.assertEqual([g["material"] for g in pagina.context["grupos"]], [self.tomada])
        self.assertContains(pagina, os_.protocolo)

    def test_reposicao_retoma_as_os_que_so_esperavam_por_ele(self):
        """CT-C05 (RF16, RF07): "Material reposto" resolve os avisos e retoma as OS que só esperavam por aquele material.

        Passos: a OS do José espera tomada e lâmpada; outra OS (do Bruno) espera só tomada; a Ivonete registra a tomada como reposta e depois a lâmpada.
        Esperado: após a tomada, a OS que só esperava tomada volta a EM_ANDAMENTO (histórico de autoria da Ivonete) e a outra continua aguardando; após a lâmpada, as duas estão em andamento e nenhum material segue em falta.
        """
        self.avisar(usuario=self.ze)
        self.avisar(material=self.lampada)
        outra = self.abrir_os_para(self.bruno, categoria="ELETRICA", descricao="Tomada da sala sem energia.")
        OrdemServicoService.categorizar(outra, "ELETRICA", self.ivonete)
        OrdemServicoService.atribuir(outra, self.ze, self.ivonete)
        self.client.post(reverse("sinalizar_falta", args=[outra.protocolo]), {"material": self.tomada.pk})

        self.entrar(self.ivonete)
        resp = self.client.post(reverse("material_reposto", args=[self.tomada.pk]), follow=True)
        self.assertContains(resp, "Tomada 10 A reposto. 1 OS voltaram ao atendimento.")
        outra.refresh_from_db()
        self.assertEqual(outra.status, StatusOS.EM_ANDAMENTO)
        self.assertEqual(outra.historicos.order_by("-id").first().alterado_por, self.ivonete)
        self.assertEqual(self.recarregar().status, StatusOS.AGUARDANDO_MATERIAL)

        self.client.post(reverse("material_reposto", args=[self.lampada.pk]))
        self.assertEqual(self.recarregar().status, StatusOS.EM_ANDAMENTO)
        self.assertFalse(Material.objects.filter(em_falta=True).exists())
        self.assertEqual(self.client.get(reverse("painel_coordenacao")).context["alertas_material_abertos"], 0)

    def test_zelador_retoma_quando_o_material_chega(self):
        """CT-C06 (RF16, RF09): com o material em mãos, o zelador retoma a OS pela ação principal e depois conclui.

        Passos: o José avisa a falta; abre a OS (ação principal "Material chegou: retomar o serviço"); retoma; conclui.
        Esperado: a OS volta a EM_ANDAMENTO, o aviso dela fica resolvido e a tomada deixa de estar em falta; a conclusão funciona em seguida.
        """
        self.avisar(usuario=self.ze)
        tela = self.client.get(reverse("detalhe_os_zelador", args=[self.os_.protocolo]))
        self.assertContains(tela, "Material chegou: retomar o serviço")
        self.assertContains(tela, "class=\"botao--principal\"", count=1)
        resp = self.client.post(reverse("retomar_os", args=[self.os_.protocolo]), follow=True)
        self.assertContains(resp, "de volta ao atendimento")
        self.assertEqual(self.recarregar().status, StatusOS.EM_ANDAMENTO)
        self.assertFalse(self.os_.alertas_falta.filter(resolvido_em__isnull=True).exists())
        self.assertFalse(Material.objects.get(pk=self.tomada.pk).em_falta)
        OrdemServicoService.concluir(self.os_, self.ze)
        self.assertEqual(self.recarregar().status, StatusOS.CONCLUIDO)

    def test_regras_e_permissoes_da_falta(self):
        """CT-C07 (RF16, RNF05): falta só com o atendimento em andamento; outro zelador e morador não avisam; só a coordenação vê a página de materiais; aviso repetido não duplica.

        Passos: avisar falta numa OS em análise; o Carlos e a Ana avisam na OS do José; morador e zelador abrem /coordenacao/materiais/; o José avisa duas vezes a mesma tomada.
        Esperado: a OS em análise explica a regra; 404 para o Carlos, 403 para a Ana; 403 na página de materiais; um único aviso aberto para a tomada.
        """
        em_analise = self.abrir_os_para(self.bruno)
        OrdemServicoService.categorizar(em_analise, "HIDRAULICA", self.ivonete)
        self.entrar(self.ivonete)
        resp = self.client.post(reverse("sinalizar_falta", args=[em_analise.protocolo]),
                                {"material": self.tomada.pk}, follow=True)
        self.assertContains(resp, "sinalizada com o atendimento em andamento")
        self.assertEqual(self.avisar(usuario=self.carlos).status_code, 404)
        self.assertEqual(self.avisar(usuario=self.ana, **self.JSON).status_code, 403)
        for usuario in (self.ana, self.ze):
            self.entrar(usuario)
            self.assertEqual(self.client.get(reverse("materiais")).status_code, 403)
        self.avisar(usuario=self.ze)
        self.avisar()
        self.assertEqual(self.os_.alertas_falta.filter(resolvido_em__isnull=True).count(), 1)

    def test_aviso_pela_fila_e_idempotente(self):
        """CT-C08 (RF16, RNF03): o aviso de falta reenviado pela fila com a mesma chave gera uma única transição e um único aviso.

        Passos: o José envia por JSON o aviso de falta duas vezes com a mesma chave e depois a retomada duas vezes com outra chave.
        Esperado: 200 em todas, a segunda de cada par com repetido=true; um registro AGUARDANDO_MATERIAL e um EM_ANDAMENTO a mais no histórico.
        """
        antes = self.os_.historicos.count()
        for _ in range(2):
            resp = self.avisar(usuario=self.ze, dados={"chave": "12121212-3434-4565-8787-909090909090"}, **self.JSON)
            self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["repetido"])
        url = reverse("retomar_os", args=[self.os_.protocolo])
        for _ in range(2):
            resp = self.client.post(url, {"chave": "56565656-7878-4999-8aaa-bcbcbcbcbcbc"}, **self.JSON)
            self.assertEqual(resp.status_code, 200)
        self.assertEqual(list(self.os_.historicos.order_by("id").values_list("status_novo", flat=True))[antes:],
                         [StatusOS.AGUARDANDO_MATERIAL, StatusOS.EM_ANDAMENTO])
        self.assertEqual(self.os_.alertas_falta.count(), 1)
