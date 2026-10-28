"""Dados e utilitários comuns aos testes de integração."""
from django.test import TestCase, override_settings

from zeladoria.models import Apartamento, Usuario
from zeladoria.servicos import OrdemServicoService

SENHA = "Zela!2026xy"

# Hash rápido apenas nos testes (o padrão PBKDF2 é propositalmente lento).
HASH_RAPIDO = override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])


@HASH_RAPIDO
class CenarioTestCase(TestCase):
    """
    Cenário padrão: dois apartamentos, dois moradores, dois zeladores e
    uma pessoa da coordenação.
    """

    @classmethod
    def setUpTestData(cls):
        # Apartamentos reais do H8, carregados pela migração 0004.
        cls.ap_a101 = Apartamento.objects.get(bloco="A", numero="101")
        cls.ap_b202 = Apartamento.objects.get(bloco="B", numero="202")
        cls.ana = Usuario.objects.create_user(
            "ana@ga.ita.br", SENHA, nome="Ana Souza", apartamento=cls.ap_a101
        )
        cls.bruno = Usuario.objects.create_user(
            "bruno@ga.ita.br", SENHA, nome="Bruno Lima", apartamento=cls.ap_b202
        )
        cls.ze = Usuario.objects.create_user(
            "ze@ga.ita.br", SENHA, nome="José Zelador", perfil=Usuario.ZELADOR
        )
        cls.carlos = Usuario.objects.create_user(
            "carlos@ga.ita.br", SENHA, nome="Carlos Zelador", perfil=Usuario.ZELADOR
        )
        cls.ivonete = Usuario.objects.create_superuser("ivonete@ga.ita.br", SENHA, nome="Ivonete")

    @staticmethod
    def dados_os(**extra):
        dados = {
            "categoria": "HIDRAULICA",
            "descricao": "A pia do banheiro está vazando por baixo.",
            "disponibilidade": "Seg a sex, depois das 18h",
        }
        dados.update(extra)
        return dados

    def abrir_os_para(self, morador, **extra):
        return OrdemServicoService.abrir_os(self.dados_os(**extra), morador)

    def entrar(self, usuario):
        self.client.force_login(usuario)
