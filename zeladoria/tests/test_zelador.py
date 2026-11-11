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
