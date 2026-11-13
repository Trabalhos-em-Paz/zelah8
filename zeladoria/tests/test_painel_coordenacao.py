"""
Testes do painel da coordenação (T11 — RF03).

    docker compose exec web python manage.py test zeladoria.tests.test_painel_coordenacao -v 2
"""
from django.urls import reverse

from zeladoria.models import Apartamento, OrdemServico, Usuario
from zeladoria.views import OS_POR_PAGINA

from .base import CenarioTestCase


class PainelCoordenacaoTests(CenarioTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        abrir = lambda morador, **extra: cls.abrir_os_para_cls(morador, **extra)  # noqa: E731
        cls.os_eletrica = abrir(cls.ana, categoria="ELETRICA", descricao="Tomada do quarto sem energia")
        cls.os_hidraulica = abrir(cls.ana, categoria="HIDRAULICA", descricao="Pia vazando no banheiro")
        cls.os_bruno = abrir(cls.bruno, categoria="HIDRAULICA", descricao="Chuveiro sem água quente")
        cls.os_bruno.status = "EM_ANDAMENTO"
        cls.os_bruno.zelador = cls.ze
        cls.os_bruno.save()
        cls.os_pintura = abrir(cls.bruno, categoria="ESTRUTURAL", descricao="Parede manchada na sala")
        cls.os_pintura.status = "CONCLUIDO"
        cls.os_pintura.zelador = cls.carlos
        cls.os_pintura.save()

    @classmethod
    def abrir_os_para_cls(cls, morador, **extra):
        from zeladoria.servicos import OrdemServicoService
        return OrdemServicoService.abrir_os(cls.dados_os(**extra), morador)

    def painel(self, **filtros):
        self.entrar(self.ivonete)
        return self.client.get(reverse("painel_coordenacao"), filtros)

    def protocolos(self, resp):
        return [os_.protocolo for os_ in resp.context["pagina"].object_list]

    def test_lista_todas_as_os_da_mais_recente(self):
        """CT-P01 (RF03): o painel lista todas as OS, da mais recente para a mais antiga."""
        resp = self.painel()
        self.assertEqual(resp.status_code, 200)
        esperado = [o.protocolo for o in (self.os_pintura, self.os_bruno, self.os_hidraulica, self.os_eletrica)]
        self.assertEqual(self.protocolos(resp), esperado)
        self.assertEqual(resp.context["total"], 4)
        for os_ in (self.os_eletrica, self.os_bruno):
            self.assertContains(resp, reverse("detalhe_os", args=[os_.protocolo]))

    def test_filtro_por_status(self):
        """CT-P02 (RF03): o filtro por status traz só as OS daquele status."""
        self.assertEqual(self.protocolos(self.painel(status="RECEBIDO")),
                         [self.os_hidraulica.protocolo, self.os_eletrica.protocolo])
        self.assertEqual(self.protocolos(self.painel(status="CONCLUIDO")), [self.os_pintura.protocolo])

    def test_filtro_por_categoria(self):
        """CT-P03 (RF03): o filtro por categoria traz só as OS daquela categoria."""
        self.assertEqual(self.protocolos(self.painel(categoria="HIDRAULICA")),
                         [self.os_bruno.protocolo, self.os_hidraulica.protocolo])

    def test_filtro_por_bloco_e_por_apartamento(self):
        """CT-P04 (RF03): filtra por bloco e por apartamento (aceita "B-202", "b202", "B 202")."""
        self.assertEqual(set(self.protocolos(self.painel(bloco="A"))),
                         {self.os_eletrica.protocolo, self.os_hidraulica.protocolo})
        for digitado in ("B-202", "b202", "B 202"):
            with self.subTest(apartamento=digitado):
                self.assertEqual(set(self.protocolos(self.painel(apartamento=digitado))),
                                 {self.os_bruno.protocolo, self.os_pintura.protocolo})

    def test_busca_filtros_combinados_e_resultado_vazio(self):
        """CT-P05 (RF03): busca por protocolo, descrição ou nome; filtros combinados; aviso quando não há resultado."""
        self.assertEqual(self.protocolos(self.painel(q=self.os_bruno.protocolo.lower())), [self.os_bruno.protocolo])
        self.assertEqual(self.protocolos(self.painel(q="vazando")), [self.os_hidraulica.protocolo])
        self.assertEqual(set(self.protocolos(self.painel(q="bruno"))),
                         {self.os_bruno.protocolo, self.os_pintura.protocolo})
        combinado = self.painel(categoria="HIDRAULICA", bloco="B", status="EM_ANDAMENTO")
        self.assertEqual(self.protocolos(combinado), [self.os_bruno.protocolo])
        vazio = self.painel(categoria="ELETRICA", bloco="B")
        self.assertEqual(self.protocolos(vazio), [])
        self.assertContains(vazio, "Nenhuma OS encontrada com estes filtros.")

    def test_so_coordenacao_acessa(self):
        """CT-P06 (RF03, RNF05): morador e zelador recebem 403; sem login, vai para o login."""
        for usuario in (self.ana, self.ze):
            with self.subTest(perfil=usuario.perfil):
                self.entrar(usuario)
                self.assertEqual(self.client.get(reverse("painel_coordenacao")).status_code, 403)
        self.client.logout()
        resp = self.client.get(reverse("painel_coordenacao"))
        self.assertRedirects(resp, f"{reverse('login')}?next={reverse('painel_coordenacao')}",
                             fetch_redirect_response=False)

    def test_filtro_por_zelador_e_sem_zelador(self):
        """CT-P09 (RF03, RF04): filtra pelas OS de um zelador ou pelas que ainda não têm zelador."""
        self.assertEqual(self.protocolos(self.painel(zelador=str(self.ze.pk))), [self.os_bruno.protocolo])
        self.assertEqual(self.protocolos(self.painel(zelador="sem")),
                         [self.os_hidraulica.protocolo, self.os_eletrica.protocolo])

    def test_contagem_por_status_respeita_os_outros_filtros(self):
        """CT-P10 (RF03): a contagem por status mostra o tamanho de cada fila, com os demais filtros aplicados."""
        contagem = {c["codigo"]: c["total"] for c in self.painel().context["contagem"]}
        self.assertEqual((contagem["RECEBIDO"], contagem["EM_ANDAMENTO"], contagem["CONCLUIDO"], contagem["RECUSADO"]),
                         (2, 1, 1, 0))
        # Com o bloco B e o status RECEBIDO escolhidos, a contagem ignora o status mas respeita o bloco.
        contagem = {c["codigo"]: c["total"] for c in self.painel(bloco="B", status="RECEBIDO").context["contagem"]}
        self.assertEqual((contagem["RECEBIDO"], contagem["EM_ANDAMENTO"], contagem["CONCLUIDO"]), (0, 1, 1))

    def test_paginacao_mantem_os_filtros(self):
        """CT-P11 (RF03, RNF01): com muitas OS, a lista é paginada e os links de página mantêm os filtros."""
        for i in range(OS_POR_PAGINA + 3):
            self.abrir_os_para(self.ana, categoria="INSTALACAO", descricao=f"Prateleira número {i} para instalar")
        resp = self.painel(categoria="INSTALACAO")
        self.assertEqual(len(resp.context["pagina"].object_list), OS_POR_PAGINA)
        self.assertEqual(resp.context["total"], OS_POR_PAGINA + 3)
        self.assertContains(resp, "categoria=INSTALACAO&amp;pagina=2")
        segunda = self.painel(categoria="INSTALACAO", pagina="2")
        self.assertEqual(len(segunda.context["pagina"].object_list), 3)
        self.assertEqual(self.painel(categoria="INSTALACAO", pagina="999").context["pagina"].number, 2)

    def test_filtros_invalidos_nao_quebram_a_pagina(self):
        """CT-P12 (RF03): apartamento inexistente ou valores estranhos mostram aviso, sem erro."""
        resp = self.painel(apartamento="Z-999")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "não está cadastrado")
        self.assertEqual(resp.context["total"], 4)
        for filtros in ({"status": "QUALQUER"}, {"zelador": "abc"}, {"pagina": "x"}, {"apartamento": "101"}):
            with self.subTest(**filtros):
                self.assertEqual(self.painel(**filtros).status_code, 200)

    def test_detalhe_volta_ao_painel(self):
        """CT-P13 (RNF02): no detalhe, a coordenação tem atalhos para voltar ao painel e editar no Admin."""
        self.entrar(self.ivonete)
        resp = self.client.get(reverse("detalhe_os", args=[self.os_bruno.protocolo]))
        self.assertContains(resp, reverse("painel_coordenacao"))
        self.assertContains(resp, reverse("admin:zeladoria_ordemservico_change", args=[self.os_bruno.pk]))
        self.entrar(self.ana)
        resp = self.client.get(reverse("detalhe_os", args=[self.os_eletrica.protocolo]))
        self.assertNotContains(resp, "Editar no Admin")

    def test_manager_de_ordens_de_servico(self):
        """CT-S11 (RF03): as consultas do OrdemServicoManager podem ser encadeadas."""
        ap_b202 = Apartamento.objects.get(bloco="B", numero="202")
        consulta = OrdemServico.objects.por_categoria("HIDRAULICA").por_apartamento(ap_b202).por_zelador(self.ze)
        self.assertEqual(list(consulta), [self.os_bruno])
        self.assertEqual(OrdemServico.objects.sem_zelador().count(), 2)
        self.assertEqual(OrdemServico.objects.buscar("").count(), 4)
        self.assertEqual(OrdemServico.objects.contagem_por_status()["RECUSADO"], 0)
        self.assertEqual(Usuario.objects.get(pk=self.ze.pk).os_atribuidas.count(), 1)
