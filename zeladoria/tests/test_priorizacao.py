"""
Testes da priorização das OS (RF06 — incremento 2).

    docker compose exec web python manage.py test zeladoria.tests.test_priorizacao -v 2
"""
from django.urls import reverse

from zeladoria.dominio import Prioridade, StatusOS
from zeladoria.models import OrdemServico
from zeladoria.servicos import OrdemServicoService, SugestorPrioridade

from .base import CenarioTestCase


class SugestaoDePrioridadeTests(CenarioTestCase):
    def test_regra_da_zeladoria_na_abertura(self):
        """CT-P20 (RF06): a OS nasce com a prioridade da regra de negócio: hidráulica e elétrica urgentes são imediatas e instalações simples, baixas.

        Passos: abrir OS com "cano estourado", "chuveiro queimado", "chuveiro queimou", "Faísca na tomada", "esgoto voltando", "prateleira", "pia pingando" e "esgoto" na categoria estrutural.
        Esperado: imediata nas cinco primeiras (inclusive a forma verbal "queimou", achada na revisão visual), baixa, média e média (a regra só vale para hidráulica e elétrica), comparando sem acentos.
        """
        casos = [
            ("HIDRAULICA", "O cano do banheiro estourou e está jorrando água.", Prioridade.IMEDIATA),
            ("ELETRICA", "Chuveiro queimado, sem água quente.", Prioridade.IMEDIATA),
            ("ELETRICA", "O chuveiro queimou e não esquenta mais.", Prioridade.IMEDIATA),
            ("ELETRICA", "Faísca saindo da tomada da cozinha.", Prioridade.IMEDIATA),
            ("HIDRAULICA", "Esgoto voltando pelo ralo do box.", Prioridade.IMEDIATA),
            ("INSTALACAO", "Instalar uma prateleira acima da mesa.", Prioridade.BAIXA),
            ("HIDRAULICA", "A pia está pingando devagar.", Prioridade.MEDIA),
            ("ESTRUTURAL", "Cheiro de esgoto perto da janela.", Prioridade.MEDIA),
        ]
        for categoria, descricao, esperada in casos:
            with self.subTest(descricao=descricao):
                self.assertEqual(SugestorPrioridade.sugerir(categoria, descricao), esperada)
                os_ = self.abrir_os_para(self.ana, categoria=categoria, descricao=descricao)
                self.assertEqual(os_.prioridade, esperada)


class PriorizarTests(CenarioTestCase):
    def setUp(self):
        self.os_ = self.abrir_os_para(self.ana)  # pia vazando: média

    def test_coordenacao_prioriza(self):
        """CT-P21 (RF06, RNF05): a coordenação define a prioridade ao categorizar ou depois, sem mudar o status.

        Passos: categorizar escolhendo prioridade alta; depois salvar prioridade imediata; tentar como morador e zelador; tentar valor inválido; tentar numa OS concluída.
        Esperado: alta e depois imediata, status AGUARDANDO_ANALISE e histórico sem registro de prioridade; 403 para morador e zelador; valor inválido e OS concluída recusados.
        """
        self.entrar(self.ivonete)
        self.client.post(reverse("categorizar_os", args=[self.os_.protocolo]),
                         {"categoria": "HIDRAULICA", "prioridade": "ALTA", "zelador": ""})
        self.os_.refresh_from_db()
        self.assertEqual((self.os_.prioridade, self.os_.status), (Prioridade.ALTA, StatusOS.AGUARDANDO_ANALISE))
        historicos = self.os_.historicos.count()

        url = reverse("priorizar_os", args=[self.os_.protocolo])
        resp = self.client.post(url, {"prioridade": "IMEDIATA"}, follow=True)
        self.assertContains(resp, "Prioridade da OS")
        self.os_.refresh_from_db()
        self.assertEqual((self.os_.prioridade, self.os_.status), (Prioridade.IMEDIATA, StatusOS.AGUARDANDO_ANALISE))
        self.assertEqual(self.os_.historicos.count(), historicos)

        for usuario in (self.ana, self.ze):
            self.entrar(usuario)
            self.assertEqual(self.client.post(url, {"prioridade": "BAIXA"}).status_code, 403)
        self.entrar(self.ivonete)
        self.client.post(url, {"prioridade": "URGENTE"})
        OrdemServicoService.atribuir(self.os_, self.ze, self.ivonete)
        OrdemServicoService.concluir(self.os_, self.ze)
        resp = self.client.post(url, {"prioridade": "BAIXA"}, follow=True)
        self.assertContains(resp, "não pode mais ser alterada")
        self.os_.refresh_from_db()
        self.assertEqual(self.os_.prioridade, Prioridade.IMEDIATA)

    def test_painel_filtra_e_ordena_por_prioridade(self):
        """CT-P22 (RF06, RF03): o painel mostra a prioridade, filtra por ela e ordena das mais urgentes para as menos urgentes.

        Passos: abrir OS baixa, imediata e média (além da média do setUp); filtrar por imediata; ordenar por "Mais urgentes primeiro".
        Esperado: coluna Prioridade na tabela; o filtro traz só a imediata; a ordenação traz imediata, médias (mais antiga primeiro) e baixa.
        """
        baixa = self.abrir_os_para(self.bruno, categoria="INSTALACAO", descricao="Pendurar um quadro na sala.")
        imediata = self.abrir_os_para(self.bruno, descricao="O cano estourou embaixo da pia.")
        media = self.abrir_os_para(self.ana, categoria="ESTRUTURAL", descricao="Rachadura fina na parede do quarto.")
        self.entrar(self.ivonete)
        resp = self.client.get(reverse("painel_coordenacao"))
        self.assertContains(resp, '<th scope="col">Prioridade</th>', html=True)
        protocolos = lambda r: [o.protocolo for o in r.context["pagina"].object_list]  # noqa: E731
        self.assertEqual(protocolos(self.client.get(reverse("painel_coordenacao"), {"prioridade": "IMEDIATA"})),
                         [imediata.protocolo])
        ordenado = self.client.get(reverse("painel_coordenacao"), {"ordem": "prioridade"})
        self.assertEqual(protocolos(ordenado),
                         [imediata.protocolo, self.os_.protocolo, media.protocolo, baixa.protocolo])
        self.assertEqual(OrdemServico.objects.count(), 4)
