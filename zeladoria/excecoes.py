"""
Erros de regra de negócio levantados pela camada de aplicação (servicos.py).

A mensagem de cada erro já é escrita para o usuário final: as views só a
exibem (mensagem na tela ou JSON para a fila offline do zelador). O atributo
``status_http`` indica a resposta adequada quando a ação vem por fetch.
"""


class RegraNegocioErro(Exception):
    """Base dos erros de regra de negócio. ``str(erro)`` é a mensagem ao usuário."""

    status_http = 400

    def __init__(self, mensagem):
        super().__init__(mensagem)
        self.mensagem = mensagem

    def __str__(self):
        return self.mensagem


class TransicaoInvalida(RegraNegocioErro):
    """A Figura 3 não prevê a mudança pedida a partir do status atual (RF07)."""

    status_http = 409


class AcaoNaoPermitida(RegraNegocioErro):
    """O perfil ou o usuário não pode executar a ação (RNF05)."""

    status_http = 403


class DadosInvalidos(RegraNegocioErro):
    """Faltou um dado obrigatório ou ele está fora do domínio."""

    status_http = 400
