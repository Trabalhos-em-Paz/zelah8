"""
Tela do zelador no navegador real: fila offline e service worker (T17 — RF09,
RNF03) e usabilidade no celular (T18 — RNF01, RNF02).

Roda no navegador real pelo Playwright; sem ele, os casos são pulados.
Pré-requisitos e opções em zeladoria/tests/navegador.py.

    python manage.py test zeladoria.tests.test_zelador_navegador -v 2
"""
from zeladoria.dominio import StatusOS

from .navegador import CELULAR, SistemaTestCase


class ZeladorSemRedeTests(SistemaTestCase):
    def test_check_sem_rede_vai_para_a_fila(self):
        """CT-Z06 (RF09, RNF03): o "check" feito sem rede fica na fila local e é enviado ao reconectar, uma única vez.

        Passos: o José abre a OS no celular; a rede cai; ele toca em "Concluir"; a fila é duplicada (simula a resposta perdida e o reenvio); a rede volta.
        Esperado: sem rede, aparece o aviso de envio salvo, o botão fica desativado e a OS continua EM_ANDAMENTO; com rede, a fila esvazia, a OS fica CONCLUIDO e há um único registro de conclusão.
        """
        os_ = self.os_atribuida_ao_ze()
        pagina = self.nova_pagina(**CELULAR)
        self.entrar(pagina, self.ze)
        pagina.goto(f"/zelador/os/{os_.protocolo}/")

        pagina.context.set_offline(True)
        pagina.click("button:has-text('Concluir (dar o check)')")
        pagina.wait_for_selector("#fila-aviso:not([hidden])")
        self.assertIn("1 envio salvo no celular", pagina.inner_text("#fila-aviso"))
        self.assertTrue(pagina.is_disabled("form.acao-principal button"))
        self.assertEqual(pagina.evaluate("window.zelah8Fila.ler().length"), 1)
        os_.refresh_from_db()
        self.assertEqual(os_.status, StatusOS.EM_ANDAMENTO)

        # A resposta da primeira tentativa "se perdeu": o mesmo envio aparece duas vezes.
        pagina.evaluate("""() => {
            const chave = Object.keys(localStorage).find(k => k.startsWith('zelah8:fila:'));
            const fila = JSON.parse(localStorage.getItem(chave));
            fila.push(JSON.parse(JSON.stringify(fila[0])));
            localStorage.setItem(chave, JSON.stringify(fila));
        }""")

        with pagina.expect_navigation():  # a fila recarrega a página após enviar
            pagina.context.set_offline(False)
        pagina.wait_for_selector("text=concluída. Bom trabalho!")
        self.assertEqual(pagina.evaluate("window.zelah8Fila.ler().length"), 0)
        os_.refresh_from_db()
        self.assertEqual(os_.status, StatusOS.CONCLUIDO)
        self.assertEqual(os_.historicos.filter(status_novo=StatusOS.CONCLUIDO).count(), 1)

    def test_telas_do_zelador_abrem_sem_rede(self):
        """CT-Z14 (RNF03): com o service worker ativo, as telas já visitadas abrem sem rede; as demais mostram "Sem conexão".

        Passos: o José abre Minhas OS e a OS; o service worker é instalado; a rede cai; ele volta a Minhas OS e tenta uma OS nunca aberta.
        Esperado: Minhas OS e a OS visitada aparecem a partir do cache; a OS nunca aberta mostra a página "Sem conexão".
        """
        os_ = self.os_atribuida_ao_ze()
        pagina = self.nova_pagina(**CELULAR)
        self.entrar(pagina, self.ze)
        pagina.evaluate("navigator.serviceWorker.ready.then(() => true)")
        pagina.reload()  # agora a página já é controlada pelo service worker
        pagina.goto(f"/zelador/os/{os_.protocolo}/")
        pagina.goto("/zelador/")

        pagina.context.set_offline(True)
        pagina.goto(f"/zelador/os/{os_.protocolo}/")
        self.assertIn(str(os_.apartamento), pagina.inner_text(".canhoto__protocolo"))
        pagina.goto("/zelador/")
        self.assertIn("Minhas OS", pagina.inner_text("h1"))
        pagina.goto("/zelador/os/H8-ZZZZZZ/")
        self.assertIn("Sem conexão", pagina.inner_text("h1"))
        pagina.context.set_offline(False)


class UsabilidadeZeladorTests(SistemaTestCase):
    def test_uma_acao_principal_e_alvos_de_toque(self):
        """CT-Z07 (RNF02, RNF01): a tela do zelador tem uma ação principal e alvos de toque de pelo menos 44 px.

        Passos: em tela de 375 px, abrir a OS do José e medir botões e links da página.
        Esperado: existe exatamente uma ação principal, que ocupa a largura do conteúdo; todos os botões e links clicáveis têm pelo menos 44 px de altura.
        """
        os_ = self.os_atribuida_ao_ze()
        pagina = self.nova_pagina(**CELULAR)
        self.entrar(pagina, self.ze)
        pagina.goto(f"/zelador/os/{os_.protocolo}/")

        self.assertEqual(pagina.locator(".botao--principal").count(), 1)
        principal = pagina.locator(".botao--principal").bounding_box()
        self.assertGreaterEqual(principal["height"], 44)
        self.assertGreaterEqual(principal["width"], 300)

        pequenos = pagina.evaluate("""() => Array.from(document.querySelectorAll('a, button, summary'))
            .filter(el => el.offsetParent !== null)
            .map(el => ({texto: el.textContent.trim().slice(0, 40), altura: el.getBoundingClientRect().height}))
            .filter(alvo => alvo.altura < 44)""")
        self.assertEqual(pequenos, [], f"Alvos de toque menores que 44 px: {pequenos}")


class FilaCompletaSemRedeTests(SistemaTestCase):
    def test_todas_as_acoes_do_zelador_sem_rede(self):
        """CT-Z15 (RNF03, RF09, RF10, RF15): sem rede, o zelador registra material, comenta e dá o check; ao reconectar, a fila envia tudo na ordem, uma vez cada.

        Passos: o José abre a OS no celular; a rede cai; ele registra 2 tomadas, escreve uma observação e conclui; a rede volta.
        Esperado: sem rede, 3 envios na fila e nada gravado; com rede, a fila esvazia e o servidor tem 2 un de tomada, a observação e a OS CONCLUIDO com um único registro de conclusão.
        """
        from decimal import Decimal

        from zeladoria.models import ConsumoMaterial, Material

        tomada = Material.objects.create(nome="Tomada 10 A", unidade_medida="un")
        os_ = self.os_atribuida_ao_ze()
        pagina = self.nova_pagina(**CELULAR)
        self.entrar(pagina, self.ze)
        pagina.goto(f"/zelador/os/{os_.protocolo}/")

        pagina.context.set_offline(True)
        pagina.click("summary:has-text('Registrar material usado')")
        pagina.select_option("#con_material", str(tomada.pk))
        pagina.fill("#con_quantidade", "2")
        pagina.click("button:has-text('Registrar')")
        pagina.fill("#obs_texto", "Troquei a tomada e testei com o carregador.")
        pagina.click("button:has-text('Adicionar observação')")
        pagina.click("button:has-text('Concluir (dar o check)')")
        pagina.wait_for_selector("#fila-aviso:not([hidden])")
        self.assertEqual(pagina.evaluate("window.zelah8Fila.ler().length"), 3)
        self.assertIn("3 envios salvos no celular", pagina.inner_text("#fila-aviso"))
        self.assertFalse(ConsumoMaterial.objects.exists())
        self.assertFalse(os_.observacoes.exists())

        with pagina.expect_navigation():
            pagina.context.set_offline(False)
        pagina.wait_for_selector("text=concluída. Bom trabalho!")
        self.assertEqual(pagina.evaluate("window.zelah8Fila.ler().length"), 0)
        os_.refresh_from_db()
        self.assertEqual(os_.status, StatusOS.CONCLUIDO)
        self.assertEqual(ConsumoMaterial.objects.get(ordem_servico=os_).quantidade, Decimal("2.00"))
        self.assertEqual(os_.observacoes.get().texto, "Troquei a tomada e testei com o carregador.")
        self.assertEqual(os_.historicos.filter(status_novo=StatusOS.CONCLUIDO).count(), 1)
