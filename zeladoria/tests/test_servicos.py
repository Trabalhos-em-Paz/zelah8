"""
Testes de unidade das regras de negócio (camada de aplicação).

    docker compose exec web python manage.py test zeladoria.tests.test_servicos -v 2
"""
import re
from unittest import mock

from zeladoria.models import HistoricoStatus, OrdemServico, Usuario
from zeladoria.servicos import GeradorProtocolo, OrdemServicoService, PoliticaAcesso

from .base import CenarioTestCase

FORMATO_PROTOCOLO = re.compile(r"^H8-[23456789ABCDEFGHJKMNPQRSTUVWXYZ]{6}$")


class GeradorProtocoloTests(CenarioTestCase):
    def test_formato(self):
        """CT-S01 (RF02): protocolo no formato H8-XXXXXX, sem caracteres ambíguos."""
        for _ in range(200):
            self.assertRegex(GeradorProtocolo.gerar(), FORMATO_PROTOCOLO)

    def test_nao_sequencial_e_sem_repeticao(self):
        """CT-S02 (RF02, RNF05): 500 protocolos distintos e sem ordem previsível."""
        gerados = [GeradorProtocolo.gerar() for _ in range(500)]
        self.assertEqual(len(set(gerados)), 500)
        self.assertNotEqual(gerados, sorted(gerados))

    def test_tenta_novamente_quando_ha_colisao(self):
        """CT-S03 (RF02): se o protocolo sorteado já existe, sorteia outro."""
        existente = self.abrir_os_para(self.ana).protocolo
        sorteios = list(existente[3:]) + list("ZZZZZZ")
        with mock.patch("zeladoria.servicos.secrets.choice", side_effect=sorteios):
            self.assertEqual(GeradorProtocolo.gerar(), "H8-ZZZZZZ")

    def test_desiste_apos_varias_colisoes(self):
        """CT-S04 (RF02): após 10 colisões seguidas, falha em vez de duplicar."""
        existente = self.abrir_os_para(self.ana).protocolo
        sorteios = list(existente[3:]) * GeradorProtocolo.TENTATIVAS
        with mock.patch("zeladoria.servicos.secrets.choice", side_effect=sorteios):
            with self.assertRaises(RuntimeError):
                GeradorProtocolo.gerar()


class AbrirOSServiceTests(CenarioTestCase):
    def test_abre_os_recebida_com_historico(self):
        """CT-S05 (RF01, RF02, RF07): OS nasce RECEBIDO, sem zelador, origem MORADOR e 1 registro de histórico."""
        os_ = self.abrir_os_para(self.ana)
        self.assertEqual(os_.status, "RECEBIDO")
        self.assertEqual(os_.apartamento, self.ap_a101)
        self.assertEqual(os_.solicitante, self.ana)
        self.assertEqual(os_.origem, "MORADOR")
        self.assertIsNone(os_.zelador)
        self.assertRegex(os_.protocolo, FORMATO_PROTOCOLO)
        historico = os_.historicos.get()
        self.assertIsNone(historico.status_anterior)
        self.assertEqual(historico.status_novo, "RECEBIDO")
        self.assertEqual(historico.alterado_por, self.ana)

    def test_morador_sem_apartamento_nao_abre_os(self):
        """CT-S06 (RF01): sem apartamento vinculado, a OS não é criada."""
        sem_ap = Usuario.objects.create_user("sem@ga.ita.br", "x", nome="Sem Ap")
        with self.assertRaises(ValueError):
            OrdemServicoService.abrir_os(self.dados_os(), sem_ap)
        self.assertEqual(OrdemServico.objects.count(), 0)
        self.assertEqual(HistoricoStatus.objects.count(), 0)


class PoliticaAcessoTests(CenarioTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from zeladoria.servicos import OrdemServicoService as S

        dados = cls.dados_os()
        cls.os_ana = S.abrir_os(dados, cls.ana)
        cls.os_bruno = S.abrir_os(dados, cls.bruno)
        cls.os_bruno.zelador = cls.ze
        cls.os_bruno.save()

    def test_morador_ve_apenas_as_proprias(self):
        """CT-S07 (RNF05): morador só enxerga as OS que abriu."""
        self.assertQuerySetEqual(PoliticaAcesso.os_visiveis_para(self.ana), [self.os_ana])

    def test_zelador_ve_apenas_as_atribuidas(self):
        """CT-S08 (RF08): zelador só enxerga as OS atribuídas a ele."""
        self.assertQuerySetEqual(PoliticaAcesso.os_visiveis_para(self.ze), [self.os_bruno])
        self.assertFalse(PoliticaAcesso.os_visiveis_para(self.carlos).exists())

    def test_coordenacao_ve_todas(self):
        """CT-S09 (RF03): coordenação enxerga todas as OS."""
        self.assertEqual(PoliticaAcesso.os_visiveis_para(self.ivonete).count(), 2)

    def test_usuario_inativo_nao_ve_nada(self):
        """CT-S10 (RNF04, RNF05): conta desativada não enxerga nenhuma OS."""
        self.ana.ativo = False
        self.ana.save()
        self.assertFalse(PoliticaAcesso.os_visiveis_para(self.ana).exists())
        self.assertFalse(PoliticaAcesso.pode_ver(self.ana, self.os_ana))
