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
from django.db import DatabaseError
from django.test import LiveServerTestCase, TestCase, override_settings
from django.urls import reverse

from zeladoria.dominio import StatusOS
from zeladoria.models import Apartamento, Material, OrdemServico, Usuario

from .base import HASH_RAPIDO, SENHA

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


class SaudeTests(TestCase):
    def test_saude_responde_com_o_banco(self):
        """CT-D10 (RNF06): /saude/ responde 200 com o banco de pé e 503 quando o banco cai, sem exigir login.

        Passos: pedir /saude/ sem login; repetir simulando falha do banco (mock do cursor).
        Esperado: {"status": "ok", "banco": "ok"} com 200; {"status": "erro"} com 503.
        """
        resp = self.client.get(reverse("saude"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"status": "ok", "banco": "ok"})
        with mock.patch("zeladoria.views.connection.cursor", side_effect=DatabaseError("sem banco")):
            resp = self.client.get(reverse("saude"))
        self.assertEqual(resp.status_code, 503)
        self.assertEqual(resp.json()["status"], "erro")


@HASH_RAPIDO
class VerificarImplantacaoTests(LiveServerTestCase):
    """O comando roda contra um servidor HTTP de verdade (o servidor de teste do Django)."""

    serialized_rollback = True  # devolve os apartamentos da migração 0004
    # 127.0.0.1 em vez de "localhost": no Windows, localhost tenta IPv6 antes
    # e cada requisição demora segundos a mais.
    host = "127.0.0.1"

    def rodar(self, *args):
        saida = StringIO()
        call_command("verificar_implantacao", self.live_server_url, "--tempo-limite", "15", *args, stdout=saida)
        return saida.getvalue()

    def test_verificacao_pos_deploy(self):
        """CT-D02 (RNF06, RF01, RF02): a verificação pós-deploy confere saúde, login e abertura de OS no ambiente publicado.

        Passos: rodar verificar_implantacao contra o servidor de teste com uma conta de morador e --abrir-os; repetir com senha errada e com um endereço sem o sistema.
        Esperado: as quatro etapas "ok" e uma OS de verificação criada com protocolo; com senha errada ou endereço errado, o comando falha (CommandError).
        """
        ap = Apartamento.objects.get(bloco="A", numero="101")
        Usuario.objects.create_user("verificacao@ga.ita.br", SENHA, nome="Verificação", apartamento=ap)
        saida = self.rodar("--email", "verificacao@ga.ita.br", "--senha", SENHA, "--abrir-os")
        self.assertEqual(saida.count("ok  "), 4, saida)
        os_ = OrdemServico.objects.get()
        self.assertIn(os_.protocolo, saida)
        self.assertTrue(os_.descricao.startswith("[Verificação automática do deploy]"))

        with self.assertRaises(CommandError):
            self.rodar("--email", "verificacao@ga.ita.br", "--senha", "errada")
        with self.assertRaises(CommandError):
            call_command("verificar_implantacao", self.live_server_url + "/nao-existe", "--tempo-limite", "5",
                         stdout=StringIO())


@HASH_RAPIDO
class CargaDemonstracaoTests(TestCase):
    def test_carga_de_demonstracao(self):
        """CT-D11 (T15, T20): a carga de demonstração cria os três perfis e OS em todos os status, sem duplicar ao rodar de novo.

        Passos: rodar carregar_demonstracao duas vezes; tentar rodar com DEBUG desligado sem --forcar e com --forcar sem senha.
        Esperado: 6 contas, 6 materiais e 6 OS (uma em cada status do ciclo) após as duas execuções; as tentativas em produção falham.
        """
        # O executor de testes do Django roda com DEBUG=False; aqui simulamos o
        # ambiente de desenvolvimento, onde a carga é permitida.
        with override_settings(DEBUG=True):
            call_command("carregar_demonstracao", stdout=StringIO())
            call_command("carregar_demonstracao", stdout=StringIO())
        self.assertEqual(Usuario.objects.filter(email__endswith="@zelah8.demo").count(), 6)
        self.assertEqual(Material.objects.count(), 6)
        self.assertEqual(set(OrdemServico.objects.values_list("status", flat=True)), set(StatusOS.values))
        self.assertEqual(OrdemServico.objects.count(), 6)
        self.assertTrue(Usuario.objects.get(email="ana@zelah8.demo").check_password("Demo!2026zelah8"))
        with override_settings(DEBUG=False):
            with self.assertRaises(CommandError):
                call_command("carregar_demonstracao", stdout=StringIO())
            with self.assertRaises(CommandError):
                call_command("carregar_demonstracao", "--forcar", stdout=StringIO())


class SenhaDeProducaoTests(TestCase):
    """Sem o HASH_RAPIDO: usa os PASSWORD_HASHERS reais do settings."""

    def test_senha_gravada_com_pbkdf2(self):
        """CT-A23 (RNF04): a senha é gravada com o algoritmo real de produção (PBKDF2), sem o hash rápido dos testes.

        Passos: criar um usuário com a configuração padrão de hash do projeto e ler o valor gravado na coluna senha_hash.
        Esperado: formato pbkdf2_sha256$iterações$sal$hash com pelo menos 600 000 iterações, e a senha confere.
        """
        usuario = Usuario.objects.create_user("pbkdf2@ga.ita.br", SENHA, nome="PBKDF2")
        algoritmo, iteracoes, sal, resumo = usuario.password.split("$", 3)
        self.assertEqual(algoritmo, "pbkdf2_sha256")
        self.assertGreaterEqual(int(iteracoes), 600_000)
        self.assertTrue(sal and resumo)
        self.assertTrue(usuario.check_password(SENHA))
        self.assertFalse(usuario.check_password(SENHA + "x"))


class ArquivosDeImplantacaoTests(TestCase):
    def test_configuracao_da_implantacao(self):
        """CT-D12 (RNF06, DEF-03): os arquivos de implantação mantêm as proteções já corrigidas e a integração contínua.

        Passos: ler docker-compose.yml, render.yaml, Dockerfile e .github/workflows/testes.yml.
        Esperado: o web espera o banco saudável (DEF-03), o Render checa /saude/, a imagem de produção não instala as dependências de teste e o workflow roda a suíte com PostgreSQL e cobertura mínima.
        """
        compose = (RAIZ / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn("pg_isready", compose)
        self.assertIn("condition: service_healthy", compose)
        self.assertIn("healthCheckPath: /saude/", (RAIZ / "render.yaml").read_text(encoding="utf-8"))
        self.assertIn("ARG INSTALAR_DEV=0", (RAIZ / "Dockerfile").read_text(encoding="utf-8"))
        workflow = (RAIZ / ".github" / "workflows" / "testes.yml").read_text(encoding="utf-8")
        for trecho in ("pull_request", "postgres:15", "coverage run manage.py test zeladoria", "docker compose up"):
            self.assertIn(trecho, workflow)
        self.assertIn("fail_under = 85", (RAIZ / ".coveragerc").read_text(encoding="utf-8"))
