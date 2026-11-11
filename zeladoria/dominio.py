"""
Enumerações do domínio do ZelaH8 (Figura 2 do Relatório Descritivo, Lab 03).

Os valores estão fixados nas regras de negócio do Documento de Requisitos
(Lab 02, seção 2.4). Por isso são enumerações no código e restrições CHECK
no banco (ver DEF-01 em models.py), e não tabelas mantidas pelo usuário.

Correção do DEF-02
------------------
Até a T11 o código usava valores diferentes do modelo de domínio
(categorias ALVENARIA/PINTURA, prioridade URGENTE e origens
APP/WEB/PRESENCIAL/TELEFONE). Os valores abaixo seguem o Lab 03 e coincidem
com as categorias que a zeladoria já usa hoje na planilha de controle de OS
(Hidráulica, Elétrica, Instalação, Estrutural e Outro). A migração
0007_dominios_lab03 converte os registros antigos.

Cada classe é um ``TextChoices`` do Django: o membro é a própria string
gravada no banco (``StatusOS.RECEBIDO == "RECEBIDO"``) e ``.label`` é o
texto exibido na tela.
"""
from django.db import models


class Perfil(models.TextChoices):
    """Perfis de acesso (RF17). A tabela usuario é única, com a coluna perfil."""

    MORADOR = "MORADOR", "Morador"
    ZELADOR = "ZELADOR", "Zelador"
    COORDENACAO = "COORDENACAO", "Coordenação"


class Categoria(models.TextChoices):
    """Categorias de serviço da zeladoria (RF05, Lab 02 seção 2.4)."""

    ESTRUTURAL = "ESTRUTURAL", "Estrutural"
    INSTALACAO = "INSTALACAO", "Instalação"
    HIDRAULICA = "HIDRAULICA", "Hidráulica"
    ELETRICA = "ELETRICA", "Elétrica"
    OUTROS = "OUTROS", "Outros"


class Prioridade(models.TextChoices):
    """
    Prioridade da OS (RF06), da mais urgente para a menos urgente.

    A ordem de declaração é usada para ordenar o painel e a tela do zelador
    (ver ``Prioridade.peso``).
    """

    IMEDIATA = "IMEDIATA", "Imediata"
    ALTA = "ALTA", "Alta"
    MEDIA = "MEDIA", "Média"
    BAIXA = "BAIXA", "Baixa"

    @classmethod
    def peso(cls, valor):
        """0 para a mais urgente; usado em ordenações feitas em Python."""
        return cls.values.index(valor) if valor in cls.values else len(cls.values)


class StatusOS(models.TextChoices):
    """
    Estados do ciclo de vida da OS (RF07), na ordem em que costumam ocorrer.

    As transições permitidas entre eles ficam em ``maquina_estados.py``
    (Figura 3 do Lab 03).
    """

    RECEBIDO = "RECEBIDO", "Recebido"
    AGUARDANDO_ANALISE = "AGUARDANDO_ANALISE", "Aguardando análise"
    EM_ANDAMENTO = "EM_ANDAMENTO", "Em andamento"
    AGUARDANDO_MATERIAL = "AGUARDANDO_MATERIAL", "Aguardando material"
    CONCLUIDO = "CONCLUIDO", "Concluído"
    RECUSADO = "RECUSADO", "Recusado"


class Origem(models.TextChoices):
    """
    Quem abriu a OS (RF12).

    MORADOR: aberta pelo próprio morador (pelo site ou relatada por ele à
    coordenação). TERCEIRO: relatada por outra pessoa, como a faxineira; o
    nome fica em ``OrdemServico.nome_terceiro``.
    """

    MORADOR = "MORADOR", "Morador"
    TERCEIRO = "TERCEIRO", "Terceiro"


# O que cada status significa para quem acompanha a OS (T24, RNF02). Usado na
# página de orientação e no detalhe da OS do morador, para que o texto de
# ajuda nunca fique diferente dos status de verdade.
DESCRICAO_STATUS = {
    StatusOS.RECEBIDO: "A OS chegou à coordenação e ainda vai ser analisada.",
    StatusOS.AGUARDANDO_ANALISE: "A coordenação confirmou o tipo de serviço e vai escolher quem atende.",
    StatusOS.EM_ANDAMENTO: "Um zelador foi designado e o serviço está em execução.",
    StatusOS.AGUARDANDO_MATERIAL: "O serviço depende de um material em falta; a coordenação foi avisada para comprar.",
    StatusOS.CONCLUIDO: "O zelador terminou o serviço.",
    StatusOS.RECUSADO: "O serviço não é feito pela zeladoria. A OS traz o motivo e a orientação.",
}
