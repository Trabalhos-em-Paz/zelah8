"""
Testes da preparação para implantação (deploy no Render / servidor).

    docker compose exec web python manage.py test zeladoria.tests.test_implantacao -v 2
"""
import os
import subprocess
import sys
from io import StringIO
from pathlib import Path
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import TestCase

from zeladoria.models import Usuario

RAIZ = Path(__file__).resolve().parents[2]


class GarantirCoordenacaoTests(TestCase):
    def rodar(self, **env):
        saida = StringIO()
        with mock.patch.dict(os.environ, env, clear=False):
            call_command("garantir_coordenacao", stdout=saida)
        return saida.getvalue()

    def test_cria_conta_da_coordenacao(self):
        """CT-D04 (RNF06): o deploy cria a conta inicial da coordenação a partir das variáveis de ambiente."""
        self.rodar(ZELAH8_ADMIN_EMAIL="Coord@GA.ita.br", ZELAH8_ADMIN_SENHA="Zela!2026xy", ZELAH8_ADMIN_NOME="Ivonete")
        conta = Usuario.objects.get(email="coord@ga.ita.br")
        self.assertEqual(conta.perfil, Usuario.COORDENACAO)
        self.assertTrue(conta.check_password("Zela!2026xy"))
        self.assertTrue(conta.is_staff)

    def test_nao_recria_nem_troca_a_senha(self):
        """CT-D05 (RNF06): em deploys seguintes, a conta existente não é alterada."""
        self.rodar(ZELAH8_ADMIN_EMAIL="coord@ga.ita.br", ZELAH8_ADMIN_SENHA="Zela!2026xy")
        saida = self.rodar(ZELAH8_ADMIN_EMAIL="coord@ga.ita.br", ZELAH8_ADMIN_SENHA="OutraSenha99")
        self.assertIn("já existe", saida)
        self.assertEqual(Usuario.objects.filter(email="coord@ga.ita.br").count(), 1)
        self.assertTrue(Usuario.objects.get(email="coord@ga.ita.br").check_password("Zela!2026xy"))

    def test_sem_variaveis_nao_faz_nada_e_senha_curta_e_recusada(self):
        """CT-D06 (RNF06): sem e-mail, nada é criado; com senha curta, o deploy acusa o erro."""
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ZELAH8_ADMIN_EMAIL", None)
            call_command("garantir_coordenacao", stdout=StringIO())
        self.assertFalse(Usuario.objects.filter(perfil=Usuario.COORDENACAO).exists())
        with self.assertRaises(CommandError):
            self.rodar(ZELAH8_ADMIN_EMAIL="c@ga.ita.br", ZELAH8_ADMIN_SENHA="curta")


class ConfiguracaoProducaoTests(TestCase):
    def configuracao(self, **env):
        """Carrega core.settings num processo novo, com as variáveis informadas."""
        ambiente = {k: v for k, v in os.environ.items()
                    if not k.startswith(("DJANGO_", "DATABASE_URL", "RENDER_", "DB_"))}
        ambiente.update(env)
        codigo = (
            "import core.settings as s; "
            "print(s.DEBUG, s.ALLOWED_HOSTS, s.CSRF_TRUSTED_ORIGINS, "
            "getattr(s, 'SECURE_SSL_REDIRECT', False), s.DATABASES['default']['HOST'])"
        )
        return subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, env=ambiente,
                              capture_output=True, text=True)

    def test_producao_exige_chave_secreta(self):
        """CT-D07 (RNF06): com DEBUG desligado e sem DJANGO_SECRET_KEY, o sistema não sobe."""
        r = self.configuracao(DJANGO_DEBUG="0")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("DJANGO_SECRET_KEY", r.stderr)

    def test_producao_no_render(self):
        """CT-D08 (RNF06): no Render, o endereço público é aceito, HTTPS é obrigatório e o banco vem da DATABASE_URL."""
        r = self.configuracao(
            DJANGO_DEBUG="0", DJANGO_SECRET_KEY="x" * 50,
            RENDER_EXTERNAL_HOSTNAME="zelah8.onrender.com",
            DATABASE_URL="postgres://u:p@ep-teste.us-east-1.aws.neon.tech:5432/zelah8",
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(
            r.stdout.strip(),
            "False ['zelah8.onrender.com'] ['https://zelah8.onrender.com'] True ep-teste.us-east-1.aws.neon.tech",
        )

    def test_desenvolvimento_continua_igual(self):
        """CT-D09 (RNF06): sem variáveis, valem os padrões do docker compose local."""
        r = self.configuracao()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "True ['localhost', '127.0.0.1', '[::1]'] [] False db")
