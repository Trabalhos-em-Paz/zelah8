"""
Camada de aplicação (regras de negócio) — classes de projeto da Figura 4
do Relatório Descritivo (Lab 03).
"""
import secrets

from django.db import transaction

from .dominio import Origem, Prioridade, StatusOS
from .models import HistoricoStatus, OrdemServico, Usuario


class GeradorProtocolo:
    """
    Gera o protocolo da OS (RF02).

    O protocolo não é sequencial: usa 6 caracteres aleatórios de um
    alfabeto sem símbolos ambíguos (sem 0/O, 1/I/L), o que impede inferir
    o protocolo de outras OS (recomendação do DER e RNF05).
    Formato: H8-XXXXXX (9 caracteres, cabe no varchar(20) do DER).
    """

    PREFIXO = "H8-"
    ALFABETO = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
    TAMANHO = 6
    TENTATIVAS = 10

    @classmethod
    def gerar(cls):
        for _ in range(cls.TENTATIVAS):
            sufixo = "".join(secrets.choice(cls.ALFABETO) for _ in range(cls.TAMANHO))
            protocolo = cls.PREFIXO + sufixo
            if not OrdemServico.objects.filter(protocolo=protocolo).exists():
                return protocolo
        raise RuntimeError("Não foi possível gerar um protocolo único.")


class PoliticaAcesso:
    """
    Política de visibilidade das OS (RF08, RNF05).

    O filtro é aplicado na consulta ao banco, e não apenas na interface:
    - morador: somente as OS que ele abriu;
    - zelador: somente as OS atribuídas a ele;
    - coordenação: todas.
    """

    @staticmethod
    def os_visiveis_para(usuario):
        consulta = OrdemServico.objects.select_related("apartamento", "zelador", "solicitante")
        if not getattr(usuario, "is_authenticated", False) or not usuario.is_active:
            return consulta.none()
        if usuario.perfil == Usuario.COORDENACAO:
            return consulta
        if usuario.perfil == Usuario.ZELADOR:
            return consulta.filter(zelador=usuario)
        if usuario.perfil == Usuario.MORADOR:
            return consulta.filter(solicitante=usuario)
        return consulta.none()

    @classmethod
    def pode_ver(cls, usuario, os_):
        return cls.os_visiveis_para(usuario).filter(pk=os_.pk).exists()


class OrdemServicoService:
    """Operações sobre a OS que envolvem mais de uma regra de negócio."""

    STATUS_INICIAL = StatusOS.RECEBIDO
    # OS aberta pelo próprio morador no site (RF12 trata a aberta por terceiro).
    ORIGEM_MORADOR = Origem.MORADOR
    # A prioridade é definida pela coordenação (RF06, incremento 2).
    # Até lá, toda OS aberta pelo morador nasce com prioridade média.
    PRIORIDADE_PADRAO = Prioridade.MEDIA

    @classmethod
    def abrir_os(cls, dados, solicitante):
        """
        Abre uma OS em nome do morador (RF01): gera o protocolo (RF02),
        grava o status inicial e o primeiro registro do histórico (RF07).
        """
        if solicitante.apartamento_id is None:
            raise ValueError("O morador precisa estar vinculado a um apartamento.")
        with transaction.atomic():
            os_ = OrdemServico.objects.create(
                protocolo=GeradorProtocolo.gerar(),
                apartamento=solicitante.apartamento,
                solicitante=solicitante,
                origem=cls.ORIGEM_MORADOR,
                categoria=dados["categoria"],
                prioridade=cls.PRIORIDADE_PADRAO,
                status=cls.STATUS_INICIAL,
                descricao=dados["descricao"],
                disponibilidade=dados["disponibilidade"],
            )
            HistoricoStatus.objects.create(
                ordem_servico=os_,
                alterado_por=solicitante,
                status_anterior=None,
                status_novo=cls.STATUS_INICIAL,
            )
        return os_


class MoradiaService:
    """Troca de apartamento do morador, com registro da mudança."""

    @staticmethod
    def trocar_apartamento(usuario, novo_apartamento, autor):
        from .models import MudancaApartamento

        anterior = usuario.apartamento
        if anterior == novo_apartamento:
            return None
        with transaction.atomic():
            usuario.apartamento = novo_apartamento
            usuario.save(update_fields=["apartamento"])
            return MudancaApartamento.objects.create(
                usuario=usuario,
                apartamento_anterior=anterior,
                apartamento_novo=novo_apartamento,
                alterado_por=autor,
            )
