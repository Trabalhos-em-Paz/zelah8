"""
Teste de ponta a ponta do ciclo completo da OS (T19 — RF01 a RF09, RNF01).

- CT-F01 e CT-F02 rodam no navegador real pelo Playwright (pulados sem ele;
  pré-requisitos e opções em zeladoria/tests/navegador.py);
- CT-F03 percorre o mesmo ciclo por requisições HTTP (django.test.Client) e
  roda em qualquer ambiente, inclusive no contêiner Docker.

    python manage.py test zeladoria.tests.test_ciclo_completo -v 2
"""
from django.urls import reverse

from zeladoria.dominio import StatusOS
from zeladoria.models import OrdemServico

from .base import SENHA, CenarioTestCase
from .navegador import CELULAR, SistemaTestCase


class CicloCompletoTests(SistemaTestCase):
    def ciclo_completo(self, opcoes_contexto, verificar_layout=False):
        """Abre, categoriza, atribui e conclui uma OS pelas telas de cada perfil."""
        layout_ok = []

        # 1. Morador abre a OS (RF01) e recebe o protocolo (RF02).
        morador = self.nova_pagina(**opcoes_contexto)
        self.entrar(morador, self.ana)
        morador.goto("/os/nova/")
        layout_ok.append(self.sem_rolagem_horizontal(morador))
        morador.select_option("#id_categoria", "HIDRAULICA")
        morador.fill("#id_descricao", "A pia do banheiro está vazando por baixo do gabinete.")
        morador.fill("#id_disponibilidade", "Seg a sex, depois das 18h")
        morador.click("button:has-text('Abrir OS')")
        morador.wait_for_selector(".canhoto__protocolo")
        protocolo = morador.inner_text(".canhoto__protocolo").strip()
        self.assertRegex(protocolo, r"^H8-[A-Z0-9]{6}$")
        self.assertIn("Recebido", morador.inner_text(".canhoto"))
        layout_ok.append(self.sem_rolagem_horizontal(morador))

        # 2. Coordenação vê no painel (RF03), categoriza (RF05) e atribui (RF04).
        coordenacao = self.nova_pagina(**opcoes_contexto)
        self.entrar(coordenacao, self.ivonete)
        coordenacao.goto("/coordenacao/")
        layout_ok.append(self.sem_rolagem_horizontal(coordenacao))
        coordenacao.click(f"a:has-text('{protocolo}')")
        coordenacao.select_option("#cat_categoria", "HIDRAULICA")
        coordenacao.select_option("#cat_zelador", str(self.ze.pk))
        coordenacao.click("button:has-text('Categorizar')")
        coordenacao.wait_for_selector("text=Atribuída a José Zelador")
        layout_ok.append(self.sem_rolagem_horizontal(coordenacao))

        # 3. Zelador vê só as suas OS (RF08) e dá o check pelo celular (RF09).
        zelador = self.nova_pagina(**opcoes_contexto)
        self.entrar(zelador, self.ze)
        self.assertTrue(zelador.url.endswith("/zelador/"))
        layout_ok.append(self.sem_rolagem_horizontal(zelador))
        zelador.click(".cartao-os__link")
        layout_ok.append(self.sem_rolagem_horizontal(zelador))
        zelador.click("button:has-text('Concluir (dar o check)')")
        zelador.wait_for_selector("text=concluída. Bom trabalho!")

        # 4. Morador acompanha o resultado (RF02).
        morador.reload()
        self.assertIn("Concluído", morador.inner_text(".canhoto"))

        os_ = OrdemServico.objects.get(protocolo=protocolo)
        self.assertEqual(os_.status, StatusOS.CONCLUIDO)
        self.assertEqual(
            list(os_.historicos.order_by("id").values_list("status_novo", flat=True)),
            [StatusOS.RECEBIDO, StatusOS.AGUARDANDO_ANALISE, StatusOS.EM_ANDAMENTO, StatusOS.CONCLUIDO],
        )
        if verificar_layout:
            self.assertTrue(all(layout_ok), "Alguma tela teve rolagem horizontal em 375 px.")

    def test_ciclo_completo_no_navegador(self):
        """CT-F01 (RF01–RF09): ciclo completo no navegador: abrir, categorizar, atribuir, executar e concluir.

        Passos: a Ana abre a OS pelo formulário; a Ivonete a encontra no painel, categoriza e atribui ao José; o José a conclui pelo celular; a Ana recarrega o detalhe.
        Esperado: protocolo H8-XXXXXX, OS CONCLUIDO vista pela Ana e histórico RECEBIDO, AGUARDANDO_ANALISE, EM_ANDAMENTO e CONCLUIDO.
        """
        self.ciclo_completo({"viewport": {"width": 1280, "height": 900}})

    def test_ciclo_completo_em_tela_de_celular(self):
        """CT-F02 (RNF01): o mesmo ciclo em tela de 375 px, sem rolagem horizontal.

        Passos: repetir o CT-F01 com os três perfis em tela de 375 x 740 com toque, medindo a largura de cada página.
        Esperado: o ciclo termina com a OS concluída e nenhuma página tem rolagem horizontal.
        """
        self.ciclo_completo(CELULAR, verificar_layout=True)


class CicloCompletoHttpTests(CenarioTestCase):
    def test_ciclo_completo_por_http(self):
        """CT-F03 (RF01–RF09, RF17): o ciclo completo da OS pelas mesmas URLs que o navegador usa, com login real de cada perfil.

        Passos: a Ana entra e abre a OS; a Ivonete entra, vê a OS no painel, categoriza e atribui ao José; o José entra, vê a OS na sua tela e dá o check; a Ana consulta o detalhe.
        Esperado: cada etapa responde como a tela espera e a OS termina CONCLUIDO, com 4 registros de histórico e autores corretos.
        """
        def entrar(usuario):
            self.client.logout()
            resp = self.client.post(reverse("login"), {"username": usuario.email, "password": SENHA})
            self.assertEqual(resp.status_code, 302)

        entrar(self.ana)
        resp = self.client.post(reverse("abrir_os"), self.dados_os(), follow=True)
        os_ = OrdemServico.objects.get()
        self.assertContains(resp, os_.protocolo)

        entrar(self.ivonete)
        self.assertContains(self.client.get(reverse("painel_coordenacao")), os_.protocolo)
        resp = self.client.post(reverse("categorizar_os", args=[os_.protocolo]),
                                {"categoria": "HIDRAULICA", "zelador": self.ze.pk}, follow=True)
        self.assertContains(resp, "Atribuída a José Zelador")

        entrar(self.ze)
        self.assertContains(self.client.get(reverse("painel_zelador")), os_.protocolo)
        tela = self.client.get(reverse("detalhe_os_zelador", args=[os_.protocolo]))
        resp = self.client.post(reverse("concluir_os", args=[os_.protocolo]),
                                {"chave": str(tela.context["chave_envio"]), "proximo": reverse("painel_zelador")},
                                follow=True)
        self.assertContains(resp, "concluída. Bom trabalho!")

        entrar(self.ana)
        resp = self.client.get(reverse("detalhe_os", args=[os_.protocolo]))
        self.assertContains(resp, "Concluído")
        os_.refresh_from_db()
        self.assertEqual(os_.status, StatusOS.CONCLUIDO)
        self.assertEqual(
            list(os_.historicos.order_by("id").values_list("status_novo", "alterado_por__email")),
            [(StatusOS.RECEBIDO, self.ana.email), (StatusOS.AGUARDANDO_ANALISE, self.ivonete.email),
             (StatusOS.EM_ANDAMENTO, self.ivonete.email), (StatusOS.CONCLUIDO, self.ze.email)],
        )
