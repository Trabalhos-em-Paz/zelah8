"""
Testes de integração da abertura e do acompanhamento das OS (T06, T07)
e da visibilidade por perfil (T10).

    docker compose exec web python manage.py test zeladoria.tests.test_ordens_servico -v 2
"""
from django.urls import reverse

from zeladoria.models import OrdemServico, Usuario

from .base import CenarioTestCase


class AberturaOSTests(CenarioTestCase):
    def test_formulario_mostra_o_apartamento_da_conta(self):
        """CT-O01 (RF01): o formulário informa o apartamento do morador."""
        self.entrar(self.ana)
        resp = self.client.get(reverse("abrir_os"))
        self.assertContains(resp, "Apartamento A-101")

    def test_abertura_valida(self):
        """CT-O02 (RF01, RF02): OS é criada e o morador vê o protocolo e o status."""
        self.entrar(self.ana)
        resp = self.client.post(reverse("abrir_os"), self.dados_os(), follow=True)
        os_ = OrdemServico.objects.get()
        self.assertRedirects(resp, reverse("detalhe_os", args=[os_.protocolo]))
        self.assertContains(resp, os_.protocolo)
        self.assertContains(resp, "Recebido")
        self.assertEqual(os_.status, "RECEBIDO")
        self.assertEqual(os_.historicos.count(), 1)

    def test_campos_obrigatorios(self):
        """CT-O03 (RF01): sem categoria, descrição ou disponibilidade, a OS não é criada."""
        self.entrar(self.ana)
        for campo in ("categoria", "descricao", "disponibilidade"):
            with self.subTest(campo=campo):
                resp = self.client.post(reverse("abrir_os"), self.dados_os(**{campo: ""}))
                self.assertEqual(resp.status_code, 200)
                self.assertTrue(resp.context["form"].has_error(campo))
        self.assertEqual(OrdemServico.objects.count(), 0)

    def test_descricao_curta_ou_so_espacos(self):
        """CT-O04 (RF01): descrição com menos de 10 caracteres úteis é recusada."""
        self.entrar(self.ana)
        for texto in ("vaza", "          "):
            with self.subTest(texto=texto):
                resp = self.client.post(reverse("abrir_os"), self.dados_os(descricao=texto))
                self.assertTrue(resp.context["form"].has_error("descricao"))
        self.assertEqual(OrdemServico.objects.count(), 0)

    def test_categoria_fora_do_dominio(self):
        """CT-O05 (RF01): categoria inexistente é recusada."""
        self.entrar(self.ana)
        resp = self.client.post(reverse("abrir_os"), self.dados_os(categoria="JARDINAGEM"))
        self.assertTrue(resp.context["form"].has_error("categoria"))

    def test_apartamento_nao_pode_ser_forjado(self):
        """CT-O06 (RNF05): enviar outro apartamento no POST não muda o apartamento da OS."""
        self.entrar(self.ana)
        self.client.post(reverse("abrir_os"), self.dados_os(apartamento=self.ap_b202.pk, solicitante=self.bruno.pk))
        os_ = OrdemServico.objects.get()
        self.assertEqual(os_.apartamento, self.ap_a101)
        self.assertEqual(os_.solicitante, self.ana)

    def test_morador_sem_apartamento_e_orientado(self):
        """CT-O07 (RF01): morador sem apartamento é avisado e não abre OS."""
        sem_ap = Usuario.objects.create_user("sem@ga.ita.br", "x", nome="Sem Ap")
        self.entrar(sem_ap)
        resp = self.client.post(reverse("abrir_os"), self.dados_os(), follow=True)
        self.assertContains(resp, "não está vinculada a um apartamento")
        self.assertEqual(OrdemServico.objects.count(), 0)


class AcompanhamentoOSTests(CenarioTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from zeladoria.servicos import OrdemServicoService as S

        cls.os_ana_1 = S.abrir_os(cls.dados_os(categoria="ELETRICA"), cls.ana)
        cls.os_ana_2 = S.abrir_os(cls.dados_os(), cls.ana)
        cls.os_bruno = S.abrir_os(cls.dados_os(), cls.bruno)
        cls.os_bruno.zelador = cls.ze
        cls.os_bruno.save()

    def test_minhas_os_lista_apenas_as_do_morador(self):
        """CT-V01 (RF02, RNF05): a lista do morador traz só as OS dele, a mais recente primeiro."""
        self.entrar(self.ana)
        resp = self.client.get(reverse("minhas_os"))
        self.assertEqual(list(resp.context["ordens"]), [self.os_ana_2, self.os_ana_1])
        self.assertNotContains(resp, self.os_bruno.protocolo)

    def test_lista_vazia_convida_a_abrir(self):
        """CT-V02 (RNF02): morador sem OS vê convite para abrir a primeira."""
        nova = Usuario.objects.create_user("nova@ga.ita.br", "x", nome="Nova", apartamento=self.ap_b202)
        self.entrar(nova)
        self.assertContains(self.client.get(reverse("minhas_os")), "Abrir a primeira OS")

    def test_detalhe_mostra_status_e_historico(self):
        """CT-V03 (RF02): o detalhe mostra protocolo, status e o andamento."""
        self.entrar(self.ana)
        resp = self.client.get(reverse("detalhe_os", args=[self.os_ana_1.protocolo]))
        self.assertContains(resp, self.os_ana_1.protocolo)
        self.assertEqual(len(resp.context["historico"]), 1)
        self.assertEqual(resp.context["historico"][0]["status"], "Recebido")

    def test_morador_nao_ve_os_de_outro_morador_pela_url(self):
        """CT-V04 (RNF05): digitar o protocolo de outra pessoa responde 404."""
        self.entrar(self.ana)
        resp = self.client.get(reverse("detalhe_os", args=[self.os_bruno.protocolo]))
        self.assertEqual(resp.status_code, 404)

    def test_protocolo_inexistente(self):
        """CT-V05: protocolo que não existe responde 404."""
        self.entrar(self.ana)
        self.assertEqual(self.client.get(reverse("detalhe_os", args=["H8-ZZZZZZ"])).status_code, 404)

    def test_zelador_ve_detalhe_so_das_atribuidas(self):
        """CT-V06 (RF08, RNF05): zelador abre a OS atribuída a ele e recebe 404 nas demais."""
        self.entrar(self.ze)
        self.assertEqual(self.client.get(reverse("detalhe_os", args=[self.os_bruno.protocolo])).status_code, 200)
        self.assertEqual(self.client.get(reverse("detalhe_os", args=[self.os_ana_1.protocolo])).status_code, 404)
        self.entrar(self.carlos)
        self.assertEqual(self.client.get(reverse("detalhe_os", args=[self.os_bruno.protocolo])).status_code, 404)

    def test_coordenacao_ve_qualquer_detalhe(self):
        """CT-V07 (RF03): coordenação abre o detalhe de qualquer OS."""
        self.entrar(self.ivonete)
        for os_ in (self.os_ana_1, self.os_bruno):
            self.assertEqual(self.client.get(reverse("detalhe_os", args=[os_.protocolo])).status_code, 200)

    def test_telas_do_morador_barram_outros_perfis(self):
        """CT-V08 (RF17, RNF05): zelador e coordenação recebem 403 nas telas do morador."""
        for usuario in (self.ze, self.ivonete):
            self.entrar(usuario)
            for nome in ("minhas_os", "abrir_os"):
                with self.subTest(perfil=usuario.perfil, pagina=nome):
                    self.assertEqual(self.client.get(reverse(nome)).status_code, 403)
            resp = self.client.post(reverse("abrir_os"), self.dados_os())
            self.assertEqual(resp.status_code, 403)
        self.assertEqual(OrdemServico.objects.count(), 3)


class LayoutTests(CenarioTestCase):
    def test_paginas_preparadas_para_celular(self):
        """CT-L01 (RNF01): as páginas declaram viewport para celular e carregam o CSS do sistema."""
        self.entrar(self.ana)
        for url in (reverse("login"), reverse("minhas_os"), reverse("abrir_os")):
            with self.subTest(url=url):
                if url == reverse("login"):
                    self.client.logout()
                resp = self.client.get(url)
                self.assertContains(resp, 'name="viewport" content="width=device-width, initial-scale=1"')
                self.assertContains(resp, "zeladoria/css/zelah8.css")
                self.entrar(self.ana)

    def test_navegacao_por_perfil(self):
        """CT-L02 (RNF02): cada perfil vê só os atalhos que pode usar."""
        self.entrar(self.ana)
        resp = self.client.get(reverse("minhas_os"))
        self.assertContains(resp, reverse("abrir_os"))
        self.assertNotContains(resp, reverse("admin:index"))
        self.entrar(self.ivonete)
        resp = self.client.get(reverse("inicio"), follow=True)
        self.assertContains(resp, reverse("admin:index"))
        self.assertContains(resp, reverse("painel_coordenacao"))
        self.assertNotContains(resp, reverse("abrir_os"))
