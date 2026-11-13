"""
Testes da máquina de estados da OS e de quem pode executar cada transição
(T14 — RF07, RNF05). Técnicas do Plano de Testes (Lab 05, seção 3.2):
teste de transição de estados e tabela de decisão perfil × transição.

    docker compose exec web python manage.py test zeladoria.tests.test_maquina_estados -v 2

As tabelas ESPERADO abaixo são a especificação (Figura 3 do Lab 03) escrita
à parte do código: se alguém mudar a tabela da MaquinaEstadosOS, os testes
apontam a divergência em vez de concordar com ela.
"""
from datetime import datetime, timezone as tz
from unittest import mock

from zeladoria.dominio import Perfil, StatusOS
from zeladoria.excecoes import AcaoNaoPermitida, DadosInvalidos, TransicaoInvalida
from zeladoria.maquina_estados import MaquinaEstadosOS
from zeladoria.models import OrdemServico, Usuario
from zeladoria.servicos import OrdemServicoService

from .base import SENHA, CenarioTestCase

S, P = StatusOS, Perfil

# Figura 3 do Lab 03: (status atual, novo status) -> perfis autorizados.
ESPERADO = {
    (S.RECEBIDO, S.AGUARDANDO_ANALISE): {P.COORDENACAO},
    (S.RECEBIDO, S.RECUSADO): {P.COORDENACAO},
    (S.AGUARDANDO_ANALISE, S.EM_ANDAMENTO): {P.COORDENACAO},
    (S.AGUARDANDO_ANALISE, S.RECUSADO): {P.COORDENACAO},
    (S.EM_ANDAMENTO, S.AGUARDANDO_MATERIAL): {P.ZELADOR, P.COORDENACAO},
    (S.AGUARDANDO_MATERIAL, S.EM_ANDAMENTO): {P.ZELADOR, P.COORDENACAO},
    (S.EM_ANDAMENTO, S.CONCLUIDO): {P.ZELADOR, P.COORDENACAO},
}

MOTIVO = "Ar-condicionado não é atendido pela zeladoria."
ORIENTACAO = "Procure a empresa de manutenção indicada pela administração do H8."


class MaquinaEstadosTestCase(CenarioTestCase):
    """Utilitários: OS em um status qualquer e execução de uma transição."""

    def os_no_status(self, status, zelador=None):
        """OS aberta pela Ana e posta diretamente em ``status`` (preparação do caso)."""
        os_ = self.abrir_os_para(self.ana)
        OrdemServico.objects.filter(pk=os_.pk).update(status=status, zelador=zelador)
        os_.refresh_from_db()
        return os_

    def autor(self, perfil):
        return {P.MORADOR: self.ana, P.ZELADOR: self.ze, P.COORDENACAO: self.ivonete}[perfil]

    def executar(self, os_, novo, autor):
        """Pede a transição pelo serviço; a recusa usa o método próprio (RF11)."""
        if novo == S.RECUSADO:
            return OrdemServicoService.recusar(os_, MOTIVO, ORIENTACAO, autor)
        return OrdemServicoService.alterar_status(os_, novo, autor)


class TransicoesTests(MaquinaEstadosTestCase):
    def test_tabela_do_codigo_e_a_da_figura_3(self):
        """CT-E01 (RF07): cada transição válida da Figura 3 é aceita (teste parametrizado).

        Passos: para cada seta da Figura 3 e cada perfil autorizado, colocar a OS no status de origem e pedir o destino.
        Esperado: a OS passa ao novo status; a tabela do código tem exatamente as 7 setas da especificação.
        """
        tabela_do_codigo = {
            (atual, novo): set(perfis)
            for atual, destinos in MaquinaEstadosOS.TRANSICOES.items()
            for novo, perfis in destinos.items()
        }
        self.assertEqual(tabela_do_codigo, ESPERADO)
        self.assertEqual(len(MaquinaEstadosOS.todas()), 7)
        for (atual, novo), perfis in ESPERADO.items():
            for perfil in perfis:
                with self.subTest(atual=atual, novo=novo, perfil=perfil):
                    os_ = self.os_no_status(atual, zelador=self.ze)
                    self.executar(os_, novo, self.autor(perfil))
                    self.assertEqual(os_.status, novo)
                    self.assertTrue(OrdemServico.objects.filter(pk=os_.pk, status=novo).exists())

    def test_transicoes_fora_da_figura_sao_recusadas(self):
        """CT-E02 (RF07): toda combinação (atual, novo) fora da Figura 3 é recusada, sem alterar a OS.

        Passos: para os 36 pares de status menos as 7 setas válidas (29 casos, incluindo o mesmo status), pedir a mudança como coordenação.
        Esperado: TransicaoInvalida; status e histórico da OS ficam como estavam.
        """
        casos = 0
        for atual in S:
            for novo in S:
                if (atual, novo) in ESPERADO:
                    continue
                casos += 1
                with self.subTest(atual=atual, novo=novo):
                    os_ = self.os_no_status(atual, zelador=self.ze)
                    historicos = os_.historicos.count()
                    with self.assertRaises(TransicaoInvalida):
                        self.executar(os_, novo, self.ivonete)
                    os_.refresh_from_db()
                    self.assertEqual(os_.status, atual)
                    self.assertEqual(os_.historicos.count(), historicos)
                    self.assertFalse(os_.transicao_valida(novo))
        self.assertEqual(casos, 29)

    def test_perfil_nao_autorizado_e_recusado(self):
        """CT-E03 (RF07, RNF05): perfil não autorizado para a transição é recusado (tabela de decisão perfil × transição).

        Passos: para cada seta da Figura 3, tentar com cada perfil fora da lista de autorizados; tentar concluir a OS de outro zelador e com conta desativada.
        Esperado: AcaoNaoPermitida em todos os casos e a OS continua no status original.
        """
        for (atual, novo), perfis in ESPERADO.items():
            for perfil in set(P) - perfis:
                with self.subTest(atual=atual, novo=novo, perfil=perfil):
                    os_ = self.os_no_status(atual, zelador=self.ze)
                    with self.assertRaises(AcaoNaoPermitida):
                        self.executar(os_, novo, self.autor(perfil))
                    os_.refresh_from_db()
                    self.assertEqual(os_.status, atual)

        # O perfil de zelador é autorizado, mas a OS é de outro zelador.
        os_ = self.os_no_status(S.EM_ANDAMENTO, zelador=self.ze)
        with self.assertRaises(AcaoNaoPermitida):
            OrdemServicoService.concluir(os_, self.carlos)
        # Conta desativada não altera nada, nem sendo da coordenação.
        inativa = Usuario.objects.create_superuser("ney@ga.ita.br", SENHA, nome="Ney")
        inativa.ativo = False
        inativa.save()
        with self.assertRaises(AcaoNaoPermitida):
            OrdemServicoService.concluir(os_, inativa)
        os_.refresh_from_db()
        self.assertEqual(os_.status, S.EM_ANDAMENTO)

    def test_transicao_aceita_grava_historico(self):
        """CT-E04 (RF07, RF02): toda transição aceita grava histórico com status anterior, novo, autor e data.

        Passos: percorrer RECEBIDO, AGUARDANDO_ANALISE, EM_ANDAMENTO, AGUARDANDO_MATERIAL, EM_ANDAMENTO e CONCLUIDO com os autores de cada etapa.
        Esperado: 6 registros, na ordem, com (anterior, novo, autor) corretos e datas preenchidas e não decrescentes.
        """
        os_ = self.abrir_os_para(self.ana)
        OrdemServicoService.alterar_status(os_, S.AGUARDANDO_ANALISE, self.ivonete)
        OrdemServico.objects.filter(pk=os_.pk).update(zelador=self.ze)
        OrdemServicoService.alterar_status(os_, S.EM_ANDAMENTO, self.ivonete)
        OrdemServicoService.alterar_status(os_, S.AGUARDANDO_MATERIAL, self.ze)
        OrdemServicoService.alterar_status(os_, S.EM_ANDAMENTO, self.ze)
        OrdemServicoService.concluir(os_, self.ze)

        historico = list(os_.historicos.order_by("alterado_em", "id"))
        self.assertEqual(
            [(h.status_anterior, h.status_novo, h.alterado_por) for h in historico],
            [
                (None, S.RECEBIDO, self.ana),
                (S.RECEBIDO, S.AGUARDANDO_ANALISE, self.ivonete),
                (S.AGUARDANDO_ANALISE, S.EM_ANDAMENTO, self.ivonete),
                (S.EM_ANDAMENTO, S.AGUARDANDO_MATERIAL, self.ze),
                (S.AGUARDANDO_MATERIAL, S.EM_ANDAMENTO, self.ze),
                (S.EM_ANDAMENTO, S.CONCLUIDO, self.ze),
            ],
        )
        datas = [h.alterado_em for h in historico]
        self.assertTrue(all(datas))
        self.assertEqual(datas, sorted(datas))

    def test_conclusao_preenche_a_data(self):
        """CT-E05 (RF07, RF09): ao concluir, concluida_em é preenchido com o horário da conclusão.

        Passos: com o relógio simulado (mock de timezone.now) em 20/11/2026 14:30, concluir uma OS em andamento.
        Esperado: concluida_em = 20/11/2026 14:30; transições que não concluem mantêm concluida_em vazio.
        """
        os_ = self.os_no_status(S.EM_ANDAMENTO, zelador=self.ze)
        OrdemServicoService.alterar_status(os_, S.AGUARDANDO_MATERIAL, self.ze)
        OrdemServicoService.alterar_status(os_, S.EM_ANDAMENTO, self.ze)
        self.assertIsNone(os_.concluida_em)

        fixo = datetime(2026, 11, 20, 17, 30, tzinfo=tz.utc)  # 14:30 em Brasília
        with mock.patch("zeladoria.servicos.timezone.now", return_value=fixo):
            OrdemServicoService.concluir(os_, self.ze)
        self.assertEqual(os_.concluida_em, fixo)
        self.assertEqual(os_.historicos.order_by("-id").first().status_novo, S.CONCLUIDO)

    def test_recusa_exige_motivo_e_orientacao(self):
        """CT-E06 (RF07, RF11): recusar exige motivo e orientação ao morador.

        Passos: recusar sem motivo, sem orientação, só com espaços e pedir RECUSADO direto pelo alterar_status; depois recusar com os dois textos.
        Esperado: DadosInvalidos nas quatro primeiras tentativas, sem mudar a OS; na última a OS fica RECUSADO com os textos (sem espaços nas pontas).
        """
        os_ = self.os_no_status(S.RECEBIDO)
        for motivo, orientacao in (("", ORIENTACAO), (MOTIVO, ""), ("   ", "  \n ")):
            with self.subTest(motivo=motivo, orientacao=orientacao):
                with self.assertRaises(DadosInvalidos):
                    OrdemServicoService.recusar(os_, motivo, orientacao, self.ivonete)
        with self.assertRaises(DadosInvalidos):
            OrdemServicoService.alterar_status(os_, S.RECUSADO, self.ivonete)
        os_.refresh_from_db()
        self.assertEqual((os_.status, os_.motivo_recusa, os_.orientacao), (S.RECEBIDO, None, None))

        OrdemServicoService.recusar(os_, f"  {MOTIVO} ", f"{ORIENTACAO}\n", self.ivonete)
        self.assertEqual((os_.status, os_.motivo_recusa, os_.orientacao), (S.RECUSADO, MOTIVO, ORIENTACAO))

    def test_concluido_e_recusado_sao_finais(self):
        """CT-E07 (RF07): CONCLUIDO e RECUSADO são estados finais, sem transição de saída.

        Passos: para cada estado final, pedir todos os status como coordenação; concluir duas vezes seguidas a mesma OS.
        Esperado: todas as tentativas são recusadas com TransicaoInvalida; o segundo "check" não grava um segundo registro de conclusão.
        """
        for final in MaquinaEstadosOS.ESTADOS_FINAIS:
            self.assertEqual(MaquinaEstadosOS.proximos(final), [])
            os_ = self.os_no_status(final, zelador=self.ze)
            self.assertTrue(os_.finalizada)
            for novo in S:
                with self.subTest(final=final, novo=novo):
                    with self.assertRaises(TransicaoInvalida):
                        OrdemServicoService.alterar_status(os_, novo, self.ivonete)

        os_ = self.os_no_status(S.EM_ANDAMENTO, zelador=self.ze)
        OrdemServicoService.concluir(os_, self.ze)
        with self.assertRaises(TransicaoInvalida):
            OrdemServicoService.concluir(os_, self.ze)
        self.assertEqual(os_.historicos.filter(status_novo=S.CONCLUIDO).count(), 1)

    def test_acoes_oferecidas_a_cada_perfil(self):
        """CT-E08 (RF07, RNF02): a máquina informa a cada perfil só os próximos status que ele pode usar.

        Passos: consultar MaquinaEstadosOS.proximos para cada status e perfil.
        Esperado: o morador não recebe nenhuma ação; o zelador só recebe as da execução; a coordenação recebe todas as setas.
        """
        for atual in S:
            with self.subTest(atual=atual):
                self.assertEqual(MaquinaEstadosOS.proximos(atual, P.MORADOR), [])
                esperado_coord = [novo for novo in S if (atual, novo) in ESPERADO]
                self.assertEqual(MaquinaEstadosOS.proximos(atual, P.COORDENACAO), esperado_coord)
        self.assertEqual(MaquinaEstadosOS.proximos(S.EM_ANDAMENTO, P.ZELADOR), [S.AGUARDANDO_MATERIAL, S.CONCLUIDO])
        self.assertEqual(MaquinaEstadosOS.proximos(S.AGUARDANDO_MATERIAL, P.ZELADOR), [S.EM_ANDAMENTO])
        self.assertEqual(MaquinaEstadosOS.proximos(S.RECEBIDO, P.ZELADOR), [])
