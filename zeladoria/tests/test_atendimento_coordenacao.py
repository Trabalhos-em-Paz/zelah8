"""
Testes das ações da coordenação na tela da OS (T12 — RF04, RF05).

    docker compose exec web python manage.py test zeladoria.tests.test_atendimento_coordenacao -v 2
"""
from django.urls import reverse

from zeladoria.dominio import StatusOS
from zeladoria.excecoes import AcaoNaoPermitida, DadosInvalidos
from zeladoria.models import OrdemServico, Usuario
from zeladoria.servicos import OrdemServicoService

from .base import SENHA, CenarioTestCase


class AtendimentoCoordenacaoTestCase(CenarioTestCase):
    """OS da Ana (hidráulica) recém-aberta e utilitários de envio dos formulários."""

    def setUp(self):
        self.os_ = self.abrir_os_para(self.ana)

    def categorizar(self, categoria="ELETRICA", zelador="", usuario=None, **extra):
        self.entrar(usuario or self.ivonete)
        dados = {"categoria": categoria, "zelador": zelador}
        return self.client.post(reverse("categorizar_os", args=[self.os_.protocolo]), dados, **extra)

    def atribuir(self, zelador, usuario=None, **extra):
        self.entrar(usuario or self.ivonete)
        dados = {"zelador": getattr(zelador, "pk", zelador)}
        return self.client.post(reverse("atribuir_os", args=[self.os_.protocolo]), dados, **extra)

    def recarregar(self):
        self.os_.refresh_from_db()
        return self.os_


class CategorizarTests(AtendimentoCoordenacaoTestCase):
    def test_categorizar_leva_para_aguardando_analise(self):
        """CT-P07 (RF05, RF07): categorizar leva a OS de RECEBIDO para AGUARDANDO_ANALISE.

        Passos: a coordenação abre a OS hidráulica da Ana e salva a categoria elétrica, sem zelador.
        Esperado: categoria ELETRICA, status AGUARDANDO_ANALISE, histórico RECEBIDO -> AGUARDANDO_ANALISE com a coordenação como autora e mensagem de confirmação.
        """
        resp = self.categorizar("ELETRICA", follow=True)
        self.assertRedirects(resp, reverse("detalhe_os", args=[self.os_.protocolo]))
        self.assertContains(resp, "categorizada como elétrica")
        os_ = self.recarregar()
        self.assertEqual((os_.categoria, os_.status, os_.zelador), ("ELETRICA", StatusOS.AGUARDANDO_ANALISE, None))
        ultimo = os_.historicos.order_by("-id").first()
        self.assertEqual((ultimo.status_anterior, ultimo.status_novo, ultimo.alterado_por),
                         (StatusOS.RECEBIDO, StatusOS.AGUARDANDO_ANALISE, self.ivonete))

    def test_categorizar_e_atribuir_no_mesmo_envio(self):
        """CT-P14 (RF04, RF05): categorizar já escolhendo o zelador leva a OS a EM_ANDAMENTO, com dois registros no histórico.

        Passos: na OS RECEBIDO, enviar categoria e zelador José juntos; repetir em outra OS com um zelador desativado.
        Esperado: a primeira fica EM_ANDAMENTO com o José e histórico RECEBIDO -> AGUARDANDO_ANALISE -> EM_ANDAMENTO; a segunda não muda (zelador inválido).
        """
        self.categorizar("HIDRAULICA", zelador=self.ze.pk)
        os_ = self.recarregar()
        self.assertEqual((os_.status, os_.zelador), (StatusOS.EM_ANDAMENTO, self.ze))
        self.assertEqual(list(os_.historicos.order_by("id").values_list("status_novo", flat=True)),
                         [StatusOS.RECEBIDO, StatusOS.AGUARDANDO_ANALISE, StatusOS.EM_ANDAMENTO])

        self.os_ = self.abrir_os_para(self.bruno)
        self.carlos.ativo = False
        self.carlos.save()
        resp = self.categorizar("HIDRAULICA", zelador=self.carlos.pk, follow=True)
        self.assertContains(resp, "Faça uma escolha válida")
        self.assertEqual(self.recarregar().status, StatusOS.RECEBIDO)

    def test_corrigir_categoria_em_atendimento_nao_muda_status(self):
        """CT-P15 (RF05): corrigir a categoria de uma OS em atendimento não altera o status nem o histórico.

        Passos: OS em andamento com o José; a coordenação troca a categoria para estrutural.
        Esperado: categoria ESTRUTURAL, status EM_ANDAMENTO e o mesmo número de registros no histórico.
        """
        self.categorizar("HIDRAULICA", zelador=self.ze.pk)
        antes = self.os_.historicos.count()
        self.categorizar("ESTRUTURAL")
        os_ = self.recarregar()
        self.assertEqual((os_.categoria, os_.status), ("ESTRUTURAL", StatusOS.EM_ANDAMENTO))
        self.assertEqual(os_.historicos.count(), antes)


class AtribuirTests(AtendimentoCoordenacaoTestCase):
    def setUp(self):
        super().setUp()
        OrdemServicoService.categorizar(self.os_, "HIDRAULICA", self.ivonete)

    def test_atribuir_aceita_so_zelador_ativo(self):
        """CT-P08 (RF04, RF07): atribuir aceita só usuário ZELADOR ativo e leva a OS a EM_ANDAMENTO.

        Passos: na OS AGUARDANDO_ANALISE, tentar atribuir a um morador, à coordenação, a um zelador desativado e a um id inexistente; depois ao José.
        Esperado: as quatro primeiras tentativas são recusadas sem mudar a OS; a última deixa a OS EM_ANDAMENTO com o José e grava o histórico.
        """
        inativo = Usuario.objects.create_user("inativo@ga.ita.br", SENHA, nome="Zelador Inativo",
                                              perfil=Usuario.ZELADOR, ativo=False)
        for invalido in (self.ana, self.ivonete, inativo, 999999):
            with self.subTest(zelador=getattr(invalido, "email", invalido)):
                resp = self.atribuir(invalido, follow=True)
                self.assertContains(resp, "Escolha um zelador ativo da lista.")
                self.assertEqual(self.recarregar().status, StatusOS.AGUARDANDO_ANALISE)
                self.assertIsNone(self.os_.zelador)

        resp = self.atribuir(self.ze, follow=True)
        self.assertContains(resp, "atribuída a José Zelador")
        os_ = self.recarregar()
        self.assertEqual((os_.status, os_.zelador), (StatusOS.EM_ANDAMENTO, self.ze))
        self.assertEqual(os_.historicos.order_by("-id").first().status_novo, StatusOS.EM_ANDAMENTO)

    def test_reatribuir_troca_quem_ve_a_os(self):
        """CT-P16 (RF04, RF08): reatribuir troca o zelador sem mudar o status; só o novo responsável enxerga a OS.

        Passos: atribuir ao José e depois reatribuir ao Carlos.
        Esperado: status continua EM_ANDAMENTO e o histórico não ganha registro; o José passa a receber 404 no detalhe e o Carlos, 200.
        """
        self.atribuir(self.ze)
        antes = self.os_.historicos.count()
        self.atribuir(self.carlos)
        os_ = self.recarregar()
        self.assertEqual((os_.status, os_.zelador), (StatusOS.EM_ANDAMENTO, self.carlos))
        self.assertEqual(os_.historicos.count(), antes)
        url = reverse("detalhe_os", args=[os_.protocolo])
        self.entrar(self.ze)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.entrar(self.carlos)
        self.assertEqual(self.client.get(url).status_code, 200)


class RegrasDasAcoesTests(AtendimentoCoordenacaoTestCase):
    def test_atribuir_antes_de_categorizar_e_os_finalizada(self):
        """CT-P17 (RF04, RF07): atribuir OS ainda RECEBIDO é recusado; OS concluída não aceita categorizar nem atribuir.

        Passos: atribuir a OS RECEBIDO; levar outra OS a CONCLUIDO e tentar categorizar e atribuir.
        Esperado: mensagens explicando o motivo, a OS não muda e a tela da OS concluída não mostra o bloco de atendimento.
        """
        resp = self.atribuir(self.ze, follow=True)
        self.assertContains(resp, "Categorize a OS antes de atribuí-la")
        self.assertEqual(self.recarregar().status, StatusOS.RECEBIDO)

        self.categorizar("HIDRAULICA", zelador=self.ze.pk)
        OrdemServicoService.concluir(self.os_, self.ze)
        for resp in (self.categorizar("ELETRICA", follow=True), self.atribuir(self.carlos, follow=True)):
            self.assertContains(resp, "está com status “Concluído” e não pode mais ser alterada")
        os_ = self.recarregar()
        self.assertEqual((os_.categoria, os_.zelador, os_.status), ("HIDRAULICA", self.ze, StatusOS.CONCLUIDO))
        self.assertNotContains(self.client.get(reverse("detalhe_os", args=[os_.protocolo])), "Atendimento</h2>")

    def test_so_coordenacao_executa_as_acoes(self):
        """CT-P18 (RNF05): morador e zelador recebem 403 nas ações da coordenação; GET não executa a ação.

        Passos: enviar categorizar e atribuir como morador dono da OS e como zelador; pedir as URLs por GET como coordenação; enviar sem login.
        Esperado: 403 para morador e zelador, 405 para GET, redirecionamento ao login sem sessão; a OS continua RECEBIDO.
        """
        for usuario in (self.ana, self.ze):
            with self.subTest(perfil=usuario.perfil):
                self.assertEqual(self.categorizar(usuario=usuario).status_code, 403)
                self.assertEqual(self.atribuir(self.ze, usuario=usuario).status_code, 403)
        self.entrar(self.ivonete)
        self.assertEqual(self.client.get(reverse("categorizar_os", args=[self.os_.protocolo])).status_code, 405)
        self.client.logout()
        resp = self.client.post(reverse("atribuir_os", args=[self.os_.protocolo]), {"zelador": self.ze.pk})
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse("login"), resp.url)
        self.assertEqual(self.recarregar().status, StatusOS.RECEBIDO)

    def test_tela_mostra_a_acao_certa_para_cada_status(self):
        """CT-P19 (RNF02, RF03): a tela da OS oferece à coordenação só a ação que cabe no status atual.

        Passos: abrir a OS como coordenação em RECEBIDO, AGUARDANDO_ANALISE e EM_ANDAMENTO; abrir como morador.
        Esperado: RECEBIDO mostra "Categorizar"; AGUARDANDO_ANALISE, "Atribuir e iniciar atendimento"; EM_ANDAMENTO, "Reatribuir"; o morador não vê o bloco de atendimento nem o nome de quem mudou o status.
        """
        url = reverse("detalhe_os", args=[self.os_.protocolo])
        self.entrar(self.ivonete)
        self.assertContains(self.client.get(url), reverse("categorizar_os", args=[self.os_.protocolo]))
        OrdemServicoService.categorizar(self.os_, "HIDRAULICA", self.ivonete)
        self.assertContains(self.client.get(url), "Atribuir e iniciar atendimento")
        OrdemServicoService.atribuir(self.os_, self.ze, self.ivonete)
        resp = self.client.get(url)
        self.assertContains(resp, "Reatribuir")
        self.assertContains(resp, "· Ivonete")  # autor da mudança, só para a coordenação

        self.entrar(self.ana)
        resp = self.client.get(url)
        self.assertNotContains(resp, "Atendimento</h2>")
        self.assertNotContains(resp, "Ivonete")

    def test_regras_no_servico(self):
        """CT-S12 (RF04, RF05, RNF05): o serviço recusa categoria inválida, zelador inválido e autor sem perfil de coordenação.

        Passos: chamar categorizar e atribuir direto no OrdemServicoService com dados e autores inválidos.
        Esperado: DadosInvalidos para categoria fora do domínio e para morador como zelador; AcaoNaoPermitida para morador e zelador como autores.
        """
        with self.assertRaises(DadosInvalidos):
            OrdemServicoService.categorizar(self.os_, "JARDINAGEM", self.ivonete)
        for autor in (self.ana, self.ze):
            with self.assertRaises(AcaoNaoPermitida):
                OrdemServicoService.categorizar(self.os_, "ELETRICA", autor)
        OrdemServicoService.categorizar(self.os_, "ELETRICA", self.ivonete)
        with self.assertRaises(DadosInvalidos):
            OrdemServicoService.atribuir(self.os_, self.ana, self.ivonete)
        with self.assertRaises(AcaoNaoPermitida):
            OrdemServicoService.atribuir(self.os_, self.ze, self.ze)
        self.assertEqual(OrdemServico.objects.get(pk=self.os_.pk).status, StatusOS.AGUARDANDO_ANALISE)


class RecusaTests(AtendimentoCoordenacaoTestCase):
    """RF11 — recusar/encerrar OS de serviço não atendido, com orientação."""

    MOTIVO = "Geladeira não é atendida pela zeladoria."
    ORIENTACAO = "Procure a assistência técnica do fabricante; a coordenação tem a lista de contatos."

    def recusar(self, **dados):
        self.entrar(self.ivonete)
        dados = {"motivo": self.MOTIVO, "orientacao": self.ORIENTACAO, **dados}
        return self.client.post(reverse("recusar_os", args=[self.os_.protocolo]), dados, follow=True)

    def test_recusa_com_orientacao_ao_morador(self):
        """CT-P23 (RF11, RF02): a coordenação recusa a OS com motivo e orientação, e o morador vê os dois na tela da OS.

        Passos: a Ivonete recusa a OS RECEBIDO da Ana pela tela da OS; a Ana abre a OS.
        Esperado: OS RECUSADO com motivo, orientação e histórico de autoria da Ivonete; a Ana vê "Por que foi recusada", o motivo e a orientação.
        """
        self.assertContains(self.recusar(), "recusada. O morador verá o motivo e a orientação.")
        os_ = self.recarregar()
        self.assertEqual((os_.status, os_.motivo_recusa, os_.orientacao), (StatusOS.RECUSADO, self.MOTIVO, self.ORIENTACAO))
        self.assertEqual(os_.historicos.order_by("-id").first().alterado_por, self.ivonete)
        self.entrar(self.ana)
        resp = self.client.get(reverse("detalhe_os", args=[os_.protocolo]))
        for texto in ("Por que foi recusada", self.MOTIVO, self.ORIENTACAO):
            self.assertContains(resp, texto)

    def test_recusa_exige_textos_e_so_antes_do_atendimento(self):
        """CT-P24 (RF11, RF07, RNF05): sem orientação a recusa não vale; OS em atendimento não oferece nem aceita recusa; morador não recusa.

        Passos: recusar sem orientação; atribuir a OS e tentar recusar; a Ana tenta recusar a própria OS.
        Esperado: mensagem pedindo a orientação e OS inalterada; em atendimento o bloco de recusa some da tela e o POST é recusado pela máquina de estados; 403 para a Ana.
        """
        self.assertContains(self.recusar(orientacao=""), "Escreva a orientação ao morador.")
        self.assertEqual(self.recarregar().status, StatusOS.RECEBIDO)
        self.categorizar("HIDRAULICA", zelador=self.ze.pk)
        tela = self.client.get(reverse("detalhe_os", args=[self.os_.protocolo]))
        self.assertNotContains(tela, reverse("recusar_os", args=[self.os_.protocolo]))
        self.assertContains(self.recusar(), "para \u201cRecusado\u201d")
        self.entrar(self.ana)
        resp = self.client.post(reverse("recusar_os", args=[self.os_.protocolo]),
                                {"motivo": "x", "orientacao": "y"})
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(self.recarregar().status, StatusOS.EM_ANDAMENTO)
