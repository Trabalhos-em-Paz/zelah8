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


class HistoricoApartamentoTests(CenarioTestCase):
    """RF14 — histórico de OS por apartamento e reincidência."""

    def url(self, ap):
        return reverse("historico_apartamento", args=[ap.bloco, ap.numero])

    def test_historico_inclui_moradores_antigos_e_terceiros(self):
        """CT-H04 (RF14): o histórico da unidade traz todas as OS dela, inclusive de moradores antigos e de terceiros, da mais recente para a mais antiga.

        Passos: a Ana abre uma OS no A-101 e muda para o C-305; uma OS de terceiro é registrada no A-101; o Bruno abre outra no A-101 depois de se mudar para lá.
        Esperado: a página do A-101 lista as três OS, a mais recente primeiro, com o resumo por categoria; a OS que a Ana abrir no C-305 não aparece.
        """
        from zeladoria.models import OrdemServico
        from zeladoria.servicos import MoradiaService

        antiga = self.abrir_os_para(self.ana)
        MoradiaService.trocar_apartamento(self.ana, Apartamento.objects.get(bloco="C", numero="305"), self.ana)
        terceiro = OrdemServico.objects.create(
            protocolo="H8-TERC22", apartamento=self.ap_a101, origem="TERCEIRO", nome_terceiro="Maria (faxineira)",
            categoria="ELETRICA", prioridade="MEDIA", status="RECEBIDO", descricao="Lâmpada do corredor queimada",
            disponibilidade="Manhã")
        MoradiaService.trocar_apartamento(self.bruno, self.ap_a101, self.bruno)
        nova = self.abrir_os_para(self.bruno)
        fora = self.abrir_os_para(self.ana)

        self.entrar(self.ivonete)
        resp = self.client.get(self.url(self.ap_a101))
        self.assertEqual([o.pk for o in resp.context["ordens"]], [nova.pk, terceiro.pk, antiga.pk])
        self.assertNotContains(resp, fora.protocolo)
        self.assertContains(resp, "Maria (faxineira)")
        resumo = {linha["categoria"]: linha["total"] for linha in resp.context["resumo"]}
        self.assertEqual(resumo, {"HIDRAULICA": 2, "ELETRICA": 1})

    def test_reincidencia_na_janela(self):
        """CT-H05 (RF14): duas OS da mesma categoria no apartamento em 180 dias são marcadas como reincidentes; OS mais antigas não contam.

        Passos: a Ana abre duas OS hidráulicas (uma há 200 dias) e depois mais uma hoje; a coordenação abre o histórico e a OS mais nova.
        Esperado: com uma recente e uma antiga, não há reincidência; com duas recentes, a linha Hidráulica fica "Reincidente" e a OS mostra "2ª OS de hidráulica em 180 dias".
        """
        from datetime import timedelta

        from zeladoria.models import OrdemServico

        antiga = self.abrir_os_para(self.ana)
        OrdemServico.objects.filter(pk=antiga.pk).update(aberta_em=timezone.now() - timedelta(days=200))
        primeira = self.abrir_os_para(self.ana)
        self.entrar(self.ivonete)
        resumo = self.client.get(self.url(self.ap_a101)).context["resumo"]
        self.assertEqual((resumo[0]["recentes"], resumo[0]["total"], resumo[0]["reincidente"]), (1, 2, False))
        self.assertNotContains(self.client.get(reverse("detalhe_os", args=[primeira.protocolo])), "ª OS de")

        segunda = self.abrir_os_para(self.ana)
        resp = self.client.get(self.url(self.ap_a101))
        self.assertTrue(resp.context["resumo"][0]["reincidente"])
        self.assertContains(resp, "Reincidente")
        self.assertContains(self.client.get(reverse("detalhe_os", args=[segunda.protocolo])),
                            "2ª OS de hidráulica em 180 dias")

    def test_acesso_busca_e_ranking(self):
        """CT-H06 (RF14, RF13, RNF05): só a coordenação vê os apartamentos; a busca aceita o formato da tela; o ranking mostra as unidades com mais OS.

        Passos: morador e zelador abrem as páginas de apartamentos; a coordenação busca "a101", "Z-1" e "A-999", abre um apartamento inexistente, vê o ranking e marca a restrição pela página.
        Esperado: 403 para morador e zelador; "a101" leva ao A-101; os dois outros mostram erro; apartamento inexistente responde 404; o ranking traz B-202 (2 OS) antes de A-101 (1 OS); a restrição fica marcada.
        """
        self.abrir_os_para(self.ana)
        self.abrir_os_para(self.bruno)
        self.abrir_os_para(self.bruno)
        for usuario in (self.ana, self.ze):
            self.entrar(usuario)
            self.assertEqual(self.client.get(reverse("apartamentos")).status_code, 403)
            self.assertEqual(self.client.get(self.url(self.ap_a101)).status_code, 403)
        self.entrar(self.ivonete)
        self.assertRedirects(self.client.get(reverse("apartamentos"), {"apartamento": "a101"}), self.url(self.ap_a101))
        for texto in ("Z-1", "A-999"):
            self.assertContains(self.client.get(reverse("apartamentos"), {"apartamento": texto}), "errorlist")
        self.assertEqual(self.client.get("/coordenacao/apartamentos/A-999/").status_code, 404)
        ranking = list(self.client.get(reverse("apartamentos")).context["mais_os"])
        self.assertEqual([(str(ap), ap.recentes) for ap in ranking], [("B-202", 2), ("A-101", 1)])
        resp = self.client.post(reverse("definir_restricao", args=["A", "101"]), {"restricao_financeira": "on"}, follow=True)
        self.assertContains(resp, "Restrição financeira marcada para o apartamento A-101.")
        self.assertTrue(Apartamento.objects.get(pk=self.ap_a101.pk).restricao_financeira)
