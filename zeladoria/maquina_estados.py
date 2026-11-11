"""
Máquina de estados da Ordem de Serviço (RF07) — T13.

Implementa a Figura 3 do Relatório Descritivo (Lab 03) e a classe de projeto
``MaquinaEstadosOS`` da Figura 4 (camada de aplicação):

    (abertura pelo morador) ──► RECEBIDO
    RECEBIDO            ──► AGUARDANDO_ANALISE   coordenação categoriza (RF05)
    RECEBIDO            ──► RECUSADO             serviço não atendido (RF11)
    AGUARDANDO_ANALISE  ──► EM_ANDAMENTO         coordenação atribui a um zelador (RF04)
    AGUARDANDO_ANALISE  ──► RECUSADO             serviço não atendido (RF11)
    EM_ANDAMENTO        ──► AGUARDANDO_MATERIAL  falta de material (RF16)
    AGUARDANDO_MATERIAL ──► EM_ANDAMENTO         material disponível
    EM_ANDAMENTO        ──► CONCLUIDO            zelador dá o "check" (RF09)

CONCLUIDO e RECUSADO são estados finais: não há transição de saída (CT-E07).

Perfis autorizados (Seção 3, suposição 2, do Lab 03: proposta da equipe a
partir do RF07, que lista os estados mas não as transições):

- a coordenação faz todas as transições, porque centraliza o fluxo no modelo
  híbrido e às vezes recebe o retorno do zelador por rádio;
- o zelador só faz as transições da execução (falta de material, retomada e
  conclusão), e apenas nas OS atribuídas a ele (ver PoliticaAcesso);
- o morador não muda status: ele abre a OS e acompanha.

Esta classe só responde "pode ou não pode". Quem aplica a mudança, grava o
histórico e verifica o dono da OS é o ``OrdemServicoService`` (servicos.py),
o único lugar do sistema que altera o status.
"""
from .dominio import Perfil, StatusOS

S = StatusOS
P = Perfil


class MaquinaEstadosOS:
    """Transições permitidas e perfis autorizados para cada uma delas."""

    ESTADO_INICIAL = S.RECEBIDO
    ESTADOS_FINAIS = frozenset({S.CONCLUIDO, S.RECUSADO})

    # status atual -> {novo status -> perfis autorizados}
    TRANSICOES = {
        S.RECEBIDO: {
            S.AGUARDANDO_ANALISE: frozenset({P.COORDENACAO}),
            S.RECUSADO: frozenset({P.COORDENACAO}),
        },
        S.AGUARDANDO_ANALISE: {
            S.EM_ANDAMENTO: frozenset({P.COORDENACAO}),
            S.RECUSADO: frozenset({P.COORDENACAO}),
        },
        S.EM_ANDAMENTO: {
            S.AGUARDANDO_MATERIAL: frozenset({P.ZELADOR, P.COORDENACAO}),
            S.CONCLUIDO: frozenset({P.ZELADOR, P.COORDENACAO}),
        },
        S.AGUARDANDO_MATERIAL: {
            S.EM_ANDAMENTO: frozenset({P.ZELADOR, P.COORDENACAO}),
        },
        S.CONCLUIDO: {},
        S.RECUSADO: {},
    }

    @classmethod
    def permitida(cls, atual, novo):
        """True se a Figura 3 tem uma seta de ``atual`` para ``novo``."""
        return novo in cls.TRANSICOES.get(atual, {})

    @classmethod
    def perfil_autorizado(cls, atual, novo, perfil):
        """True se ``perfil`` pode executar a transição ``atual -> novo``."""
        return perfil in cls.TRANSICOES.get(atual, {}).get(novo, frozenset())

    @classmethod
    def eh_final(cls, status):
        return status in cls.ESTADOS_FINAIS

    @classmethod
    def proximos(cls, atual, perfil=None):
        """
        Status alcançáveis a partir de ``atual``; com ``perfil``, só os que esse
        perfil pode executar. A ordem segue a declaração de StatusOS.
        """
        destinos = cls.TRANSICOES.get(atual, {})
        return [
            s for s in StatusOS
            if s in destinos and (perfil is None or perfil in destinos[s])
        ]

    @classmethod
    def todas(cls):
        """Lista de pares (atual, novo) válidos — usada nos testes parametrizados."""
        return [(atual, novo) for atual, destinos in cls.TRANSICOES.items() for novo in destinos]
