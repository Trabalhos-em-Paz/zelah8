"""
Camada de aplicação (regras de negócio) — classes de projeto da Figura 4
do Relatório Descritivo (Lab 03).
"""
import secrets

from .models import OrdemServico, Usuario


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
