"""
Testes da tela do zelador no celular (T16 — RF08; T17 — RF09, RNF03;
T18 — RNF01, RNF02).

    docker compose exec web python manage.py test zeladoria.tests.test_zelador -v 2
"""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from zeladoria.dominio import StatusOS
from zeladoria.models import OrdemServico
from zeladoria.servicos import OrdemServicoService

from .base import CenarioTestCase


class ZeladorTestCase(CenarioTestCase):
    """OS já categorizadas e atribuídas pela coordenação, prontas para o zelador."""

    def os_atribuida(self, zelador, morador=None, **extra):
        os_ = self.abrir_os_para(morador or self.ana, **extra)
        OrdemServicoService.categorizar(os_, os_.categoria, self.ivonete)
        OrdemServicoService.atribuir(os_, zelador, self.ivonete)
        return os_


class TelaZeladorTests(ZeladorTestCase):
    def test_zelador_ve_so_as_suas_os(self):
        """CT-Z01 (RF08, RNF05): na tela do celular o zelador vê só as OS atribuídas a ele.

        Passos: atribuir duas OS ao José e uma ao Carlos, deixar uma sem zelador; abrir /zelador/ como José.
        Esperado: aparecem só as duas OS do José; a do Carlos e a sem zelador não aparecem; o login do zelador leva direto a essa tela.
        """
        do_ze = [self.os_atribuida(self.ze), self.os_atribuida(self.ze, self.bruno)]
        do_carlos = self.os_atribuida(self.carlos)
        sem_zelador = self.abrir_os_para(self.bruno)
        self.entrar(self.ze)
        resp = self.client.get(reverse("painel_zelador"))
        self.assertEqual({o.pk for o in resp.context["em_execucao"]}, {o.pk for o in do_ze})
        for os_ in do_ze:
            self.assertContains(resp, reverse("detalhe_os_zelador", args=[os_.protocolo]))
        for os_ in (do_carlos, sem_zelador):
            self.assertNotContains(resp, os_.protocolo)
        self.assertRedirects(self.client.get(reverse("inicio")), reverse("painel_zelador"))

    def test_os_de_outro_zelador_pela_url(self):
        """CT-Z02 (RF08, RNF05): a OS de outro zelador acessada pela URL responde 404.

        Passos: com uma OS atribuída ao Carlos, o José digita o endereço dela na tela do zelador e no detalhe geral.
        Esperado: 404 nas duas URLs; o Carlos abre a mesma OS normalmente.
        """
        os_ = self.os_atribuida(self.carlos)
        self.entrar(self.ze)
        for nome in ("detalhe_os_zelador", "detalhe_os"):
            with self.subTest(url=nome):
                self.assertEqual(self.client.get(reverse(nome, args=[os_.protocolo])).status_code, 404)
        self.entrar(self.carlos)
        self.assertEqual(self.client.get(reverse("detalhe_os_zelador", args=[os_.protocolo])).status_code, 200)

    def test_ordem_por_prioridade_e_concluidas_recentes(self):
        """CT-Z08 (RF06, RF08): a lista vem da mais urgente para a menos urgente, e as concluídas recentes ficam à parte.

        Passos: atribuir ao José OS de prioridade baixa, imediata e média; concluir uma OS hoje e outra há 10 dias.
        Esperado: ordem imediata, média, baixa; a concluída hoje aparece em "Concluídas nos últimos 7 dias" e a de 10 dias não.
        """
        baixa, imediata, media = (self.os_atribuida(self.ze) for _ in range(3))
        for os_, prioridade in ((baixa, "BAIXA"), (imediata, "IMEDIATA"), (media, "MEDIA")):
            OrdemServico.objects.filter(pk=os_.pk).update(prioridade=prioridade)
        hoje, antiga = self.os_atribuida(self.ze), self.os_atribuida(self.ze)
        for os_ in (hoje, antiga):
            OrdemServicoService.concluir(os_, self.ze)
        OrdemServico.objects.filter(pk=antiga.pk).update(concluida_em=timezone.now() - timedelta(days=10))

        self.entrar(self.ze)
        resp = self.client.get(reverse("painel_zelador"))
        self.assertEqual([o.pk for o in resp.context["em_execucao"]], [imediata.pk, media.pk, baixa.pk])
        self.assertEqual([o.pk for o in resp.context["concluidas"]], [hoje.pk])
        self.assertContains(resp, "Concluídas nos últimos 7 dias (1)")

    def test_detalhe_para_a_visita_sem_dados_de_contato(self):
        """CT-Z09 (RF08, RNF05): o detalhe do zelador mostra apartamento, disponibilidade e descrição, sem dados da coordenação.

        Passos: o José abre a OS da Ana (com celular cadastrado) pela tela do zelador e pelo detalhe geral.
        Esperado: as duas URLs mostram a versão do zelador com apartamento A-101 e o horário em que pode entrar; não aparecem o celular, o link do WhatsApp nem o Admin.
        """
        self.ana.celular = "+5512998765432"
        self.ana.save()
        os_ = self.os_atribuida(self.ze)
        self.entrar(self.ze)
        for nome in ("detalhe_os_zelador", "detalhe_os"):
            with self.subTest(url=nome):
                resp = self.client.get(reverse(nome, args=[os_.protocolo]))
                self.assertTemplateUsed(resp, "zeladoria/zelador/detalhe.html")
                self.assertContains(resp, "A-101")
                self.assertContains(resp, "Seg a sex, depois das 18h")
                for proibido in ("99876", "wa.me", "/admin/"):
                    self.assertNotContains(resp, proibido)

    def test_so_zelador_acessa_a_tela(self):
        """CT-Z10 (RNF05): morador e coordenação recebem 403 na tela do zelador; sem login vai para o login.

        Passos: abrir /zelador/ e o detalhe do zelador como morador, como coordenação e sem login.
        Esperado: 403, 403 e redirecionamento para /entrar/.
        """
        os_ = self.os_atribuida(self.ze)
        for usuario in (self.ana, self.ivonete):
            self.entrar(usuario)
            for url in (reverse("painel_zelador"), reverse("detalhe_os_zelador", args=[os_.protocolo])):
                with self.subTest(perfil=usuario.perfil, url=url):
                    self.assertEqual(self.client.get(url).status_code, 403)
        self.client.logout()
        resp = self.client.get(reverse("painel_zelador"))
        self.assertRedirects(resp, f"{reverse('login')}?next={reverse('painel_zelador')}", fetch_redirect_response=False)
        self.assertEqual(os_.status, StatusOS.EM_ANDAMENTO)


class CheckConclusaoTests(ZeladorTestCase):
    """T17 — check de conclusão (RF09) e envio idempotente (RNF03)."""

    JSON = {"HTTP_ACCEPT": "application/json"}

    def setUp(self):
        self.os_ = self.os_atribuida(self.ze)
        self.url = reverse("concluir_os", args=[self.os_.protocolo])

    def concluir(self, usuario=None, chave=None, json=False, follow=False, **dados):
        if usuario:
            self.entrar(usuario)
        if chave:
            dados["chave"] = chave
        return self.client.post(self.url, dados, follow=follow, **(self.JSON if json else {}))

    def test_check_conclui_a_os_atribuida(self):
        """CT-Z03 (RF09): o "check" de conclusão em OS atribuída ao zelador a leva a CONCLUIDO.

        Passos: o José abre a OS no celular e toca em "Concluir (dar o check)" (POST com a chave do formulário).
        Esperado: volta para Minhas OS com a mensagem de conclusão; a OS fica CONCLUIDO, com concluida_em e histórico de autoria do José.
        """
        self.entrar(self.ze)
        tela = self.client.get(reverse("detalhe_os_zelador", args=[self.os_.protocolo]))
        self.assertContains(tela, self.url)
        chave = str(tela.context["chave_envio"])
        resp = self.concluir(chave=chave, proximo=reverse("painel_zelador"), follow=True)
        self.assertRedirects(resp, reverse("painel_zelador"))
        self.assertContains(resp, "concluída. Bom trabalho!")
        self.os_.refresh_from_db()
        self.assertEqual(self.os_.status, StatusOS.CONCLUIDO)
        self.assertIsNotNone(self.os_.concluida_em)
        ultimo = self.os_.historicos.order_by("-id").first()
        self.assertEqual((ultimo.status_novo, ultimo.alterado_por), (StatusOS.CONCLUIDO, self.ze))

    def test_check_em_os_nao_atribuida_e_recusado(self):
        """CT-Z04 (RF09, RNF05): o "check" em OS não atribuída ao zelador é recusado.

        Passos: o Carlos envia o check da OS do José; a Ana (dona da OS) envia o mesmo check.
        Esperado: 404 para o Carlos (a OS não existe para ele) e 403 para a Ana; a OS continua EM_ANDAMENTO.
        """
        self.assertEqual(self.concluir(self.carlos).status_code, 404)
        resp = self.concluir(self.ana, json=True)
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(resp.json()["ok"])
        self.os_.refresh_from_db()
        self.assertEqual(self.os_.status, StatusOS.EM_ANDAMENTO)

    def test_reenvio_com_a_mesma_chave_registra_uma_vez(self):
        """CT-Z05 (RF09, RNF03): o reenvio do mesmo "check" (mesma chave de idempotência) gera um único registro.

        Passos: enviar o check duas vezes com a mesma chave, como a fila faz quando a resposta se perde; usar a mesma chave em outra OS; enviar uma chave malformada.
        Esperado: as duas primeiras respostas são 200 (a segunda com repetido=true), há 1 registro de conclusão e 1 envio gravado; a chave reaproveitada e a malformada recebem 400.
        """
        from zeladoria.models import EnvioIdempotente

        chave = "6f1c2f3e-8a4b-4c5d-9e6f-7a8b9c0d1e2f"
        primeira = self.concluir(self.ze, chave=chave, json=True)
        segunda = self.concluir(chave=chave, json=True)
        self.assertEqual((primeira.status_code, segunda.status_code), (200, 200))
        self.assertEqual((primeira.json()["repetido"], segunda.json()["repetido"]), (False, True))
        self.assertEqual(segunda.json()["status"], StatusOS.CONCLUIDO)
        self.assertEqual(self.os_.historicos.filter(status_novo=StatusOS.CONCLUIDO).count(), 1)
        self.assertEqual(EnvioIdempotente.objects.filter(chave=chave).count(), 1)

        outra = self.os_atribuida(self.ze)
        resp = self.client.post(reverse("concluir_os", args=[outra.protocolo]), {"chave": chave}, **self.JSON)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("já foi usada", resp.json()["erro"])
        resp = self.client.post(reverse("concluir_os", args=[outra.protocolo]), {"chave": "abc"}, **self.JSON)
        self.assertEqual(resp.status_code, 400)
        outra.refresh_from_db()
        self.assertEqual(outra.status, StatusOS.EM_ANDAMENTO)

    def test_contrato_json_da_fila(self):
        """CT-Z11 (RNF03): as respostas dizem à fila o que fazer: 401 sem sessão, 409 quando a OS já mudou; o POST comum continua funcionando.

        Passos: enviar o check sem login pedindo JSON; concluir pela coordenação; reenviar o check do José com outra chave; enviar sem JavaScript (sem chave) numa OS nova, duas vezes.
        Esperado: 401 com ok=false; a coordenação conclui (200); o reenvio recebe 409 com a explicação; o POST comum conclui na primeira vez e mostra o erro na segunda.
        """
        self.client.logout()
        resp = self.client.post(self.url, {"chave": "11111111-2222-4333-8444-555555555555"}, **self.JSON)
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp["Content-Type"], "application/json")
        self.assertFalse(resp.json()["ok"])

        self.assertEqual(self.concluir(self.ivonete, json=True).status_code, 200)
        resp = self.concluir(self.ze, chave="22222222-3333-4444-8555-666666666666", json=True)
        self.assertEqual(resp.status_code, 409)
        self.assertIn("não pode mais mudar de status", resp.json()["erro"])

        nova = self.os_atribuida(self.ze)
        url = reverse("concluir_os", args=[nova.protocolo])
        self.assertContains(self.client.post(url, follow=True), "concluída. Bom trabalho!")
        self.assertContains(self.client.post(url, follow=True), "não pode mais mudar de status")


class FuncionamentoSemRedeTests(ZeladorTestCase):
    """T17 — service worker, manifesto e página de reserva (RNF03)."""

    def test_service_worker_manifesto_e_pagina_offline(self):
        """CT-Z12 (RNF03, RNF01): o service worker, o manifesto e a página sem conexão são servidos corretamente.

        Passos: pedir /zelador/sw.js, /zelador/manifest.webmanifest e /zelador/offline/ sem login.
        Esperado: o service worker é JavaScript sem cache HTTP, com a versão e os arquivos a guardar; o manifesto tem escopo /zelador/; a página offline abre (200).
        """
        resp = self.client.get(reverse("service_worker"))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp["Content-Type"].startswith("application/javascript"))
        self.assertEqual(resp["Cache-Control"], "no-cache")
        corpo = resp.content.decode()
        for trecho in ("zeladoria/css/zelah8.css", "zeladoria/js/fila-offline.js", reverse("offline_zelador")):
            self.assertIn(trecho, corpo)
        self.assertRegex(corpo, r'var VERSAO = "[0-9a-f]{12}";')

        manifesto = self.client.get(reverse("manifesto"))
        self.assertEqual(manifesto["Content-Type"], "application/manifest+json")
        dados = manifesto.json()
        self.assertEqual((dados["scope"], dados["start_url"]), (reverse("painel_zelador"),) * 2)

        self.assertContains(self.client.get(reverse("offline_zelador")), "Sem conexão")

    def test_fila_so_na_tela_do_zelador(self):
        """CT-Z13 (RNF03, RNF05): as páginas do zelador carregam a fila e registram o service worker; as do morador não.

        Passos: abrir Minhas OS como zelador e como morador.
        Esperado: no zelador aparecem fila-offline.js, o registro do service worker, o manifesto e o aviso de pendências; no morador, nada disso.
        """
        self.entrar(self.ze)
        resp = self.client.get(reverse("painel_zelador"))
        for trecho in ("zeladoria/js/fila-offline.js", reverse("service_worker"), reverse("manifesto"),
                       'id="fila-aviso"', f'data-usuario="{self.ze.pk}"'):
            self.assertContains(resp, trecho)
        self.entrar(self.ana)
        resp = self.client.get(reverse("minhas_os"))
        for trecho in ("fila-offline.js", reverse("service_worker"), 'id="fila-aviso"'):
            self.assertNotContains(resp, trecho)
