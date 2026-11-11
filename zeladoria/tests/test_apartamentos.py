"""
Testes da restrição financeira (RF13) e do histórico de OS por apartamento
(RF14) — incremento 2.

    docker compose exec web python manage.py test zeladoria.tests.test_apartamentos -v 2
"""
from django.urls import reverse
from django.utils import timezone

from zeladoria.excecoes import AcaoNaoPermitida
from zeladoria.models import Apartamento
from zeladoria.servicos import ApartamentoService, OrdemServicoService

from .base import CenarioTestCase


class RestricaoFinanceiraTests(CenarioTestCase):
    def setUp(self):
        self.os_ana = self.abrir_os_para(self.ana)          # A-101
        self.os_bruno = self.abrir_os_para(self.bruno)      # B-202
        ApartamentoService.definir_restricao(self.ap_a101, True, self.ivonete)

    def test_coordenacao_ve_a_sinalizacao(self):
        """CT-H01 (RF13): a coordenação vê a restrição financeira na tela da OS e no painel, e pode filtrar por ela.

        Passos: marcar A-101 com restrição; abrir a OS da Ana e o painel como coordenação; filtrar "Só unidades com restrição financeira".
        Esperado: aviso "Unidade com restrição financeira" com a data na OS da Ana (e não na do Bruno); selo na linha do A-101; o filtro traz só a OS da Ana.
        """
        self.entrar(self.ivonete)
        resp = self.client.get(reverse("detalhe_os", args=[self.os_ana.protocolo]))
        self.assertContains(resp, "Unidade com restrição financeira")
        self.assertContains(resp, timezone.localtime(self.ap_a101.restricao_atualizada_em).strftime("%d/%m/%Y"))
        self.assertNotContains(self.client.get(reverse("detalhe_os", args=[self.os_bruno.protocolo])),
                               "Unidade com restrição financeira")
        painel = self.client.get(reverse("painel_coordenacao"))
        self.assertContains(painel, "selo--alerta", count=1)
        filtrado = self.client.get(reverse("painel_coordenacao"), {"restricao": "on"})
        self.assertEqual([o.pk for o in filtrado.context["pagina"].object_list], [self.os_ana.pk])

    def test_morador_e_zelador_nao_veem(self):
        """CT-H02 (RF13, RNF05): dados de restrição financeira ficam restritos à coordenação.

        Passos: com A-101 marcado, a Ana abre Minhas OS e a OS; o José, com a OS atribuída, abre a lista e a OS.
        Esperado: nenhuma dessas páginas menciona restrição financeira ou inadimplência.
        """
        OrdemServicoService.categorizar(self.os_ana, "HIDRAULICA", self.ivonete)
        OrdemServicoService.atribuir(self.os_ana, self.ze, self.ivonete)
        paginas = [
            (self.ana, reverse("minhas_os")), (self.ana, reverse("detalhe_os", args=[self.os_ana.protocolo])),
            (self.ze, reverse("painel_zelador")), (self.ze, reverse("detalhe_os_zelador", args=[self.os_ana.protocolo])),
        ]
        for usuario, url in paginas:
            with self.subTest(perfil=usuario.perfil, url=url):
                self.entrar(usuario)
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 200)
                for termo in ("restrição financeira", "Restrição financeira", "inadimplente", "inadimplência"):
                    self.assertNotContains(resp, termo)

    def test_data_da_restricao_e_permissao(self):
        """CT-H03 (RF13): a data da restrição só muda quando a restrição muda; só a coordenação a altera, inclusive pelo Admin.

        Passos: salvar o apartamento sem mexer na restrição; retirar a restrição pelo serviço; o José tenta marcá-la; a coordenação marca pela ação em lote do Admin.
        Esperado: a data não muda no primeiro save e muda nos demais; o José recebe AcaoNaoPermitida; a ação do Admin marca e grava a data.
        """
        marcada_em = Apartamento.objects.get(pk=self.ap_a101.pk).restricao_atualizada_em
        self.assertIsNotNone(marcada_em)
        ap = Apartamento.objects.get(pk=self.ap_a101.pk)
        ap.save()
        self.assertEqual(Apartamento.objects.get(pk=ap.pk).restricao_atualizada_em, marcada_em)
        self.assertTrue(ApartamentoService.definir_restricao(ap, False, self.ivonete))
        self.assertFalse(ApartamentoService.definir_restricao(ap, False, self.ivonete))
        ap.refresh_from_db()
        self.assertFalse(ap.restricao_financeira)
        self.assertGreater(ap.restricao_atualizada_em, marcada_em)
        with self.assertRaises(AcaoNaoPermitida):
            ApartamentoService.definir_restricao(ap, True, self.ze)

        self.entrar(self.ivonete)
        self.client.post(reverse("admin:zeladoria_apartamento_changelist"),
                         {"action": "marcar_restricao", "_selected_action": [self.ap_b202.pk]})
        b202 = Apartamento.objects.get(pk=self.ap_b202.pk)
        self.assertTrue(b202.restricao_financeira)
        self.assertIsNotNone(b202.restricao_atualizada_em)
