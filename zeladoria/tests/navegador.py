"""
Infraestrutura dos testes de sistema no navegador real (T17, T18, T19).

Usam o Playwright para dirigir um Chromium de verdade contra o servidor de
teste do Django (StaticLiveServerTestCase), com JavaScript, service worker,
tela de celular e queda de rede simulada (Plano de Testes, Lab 05, seção 5).

Pré-requisito (fora do requirements.txt, porque só os testes precisam):

    pip install playwright
    playwright install chromium        # ou use um navegador já instalado:
    set ZELAH8_NAVEGADOR=chrome        # "chrome" ou "msedge" (Windows/macOS)

Executar só os testes de navegador:

    python manage.py test zeladoria --tag=sistema -v 2

Sem o Playwright (ou sem navegador), estes casos são pulados (skipped) e o
restante da suíte roda normalmente — é o que acontece no contêiner Docker.
"""
import os
import unittest

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connections
from django.test import tag

from zeladoria.models import Apartamento, Usuario
from zeladoria.servicos import OrdemServicoService

from .base import HASH_RAPIDO, SENHA

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - depende do ambiente
    sync_playwright = None

# Canal do navegador: vazio usa o Chromium baixado pelo "playwright install".
CANAL = os.environ.get("ZELAH8_NAVEGADOR", "").strip() or None
CELULAR = {"viewport": {"width": 375, "height": 740}, "is_mobile": True, "has_touch": True}


@unittest.skipIf(sync_playwright is None, "Playwright não instalado (pip install playwright).")
@tag("sistema")
@HASH_RAPIDO
class SistemaTestCase(StaticLiveServerTestCase):
    """Servidor de teste + um navegador por classe; um contexto (perfil limpo) por usuário."""

    # Os apartamentos vêm da migração 0004; TransactionTestCase limpa o banco
    # entre testes, e o serialized_rollback os devolve.
    serialized_rollback = True

    @classmethod
    def setUpClass(cls):
        # O Playwright síncrono roda um laço asyncio na mesma thread dos testes;
        # sem isto o Django recusaria as consultas ao banco feitas pelo teste.
        cls._async_anterior = os.environ.get("DJANGO_ALLOW_ASYNC_UNSAFE")
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        # Com esse laço ativo, o asgiref.Local do Django entrega outra conexão
        # ao banco nesta mesma thread, sem a cópia serializada do banco que o
        # serialized_rollback usa. Guardamos a cópia antes de iniciar o
        # navegador e a devolvemos em _fixture_setup.
        cls._copia_serializada = {
            alias: getattr(connections[alias], "_test_serialized_contents", None)
            for alias in cls._databases_names(include_mirrors=False)
        }
        super().setUpClass()
        cls.playwright = sync_playwright().start()
        try:
            cls.navegador = cls.playwright.chromium.launch(channel=CANAL) if CANAL else cls.playwright.chromium.launch()
        except Exception as erro:  # navegador não instalado nesta máquina
            cls.playwright.stop()
            super().tearDownClass()
            raise unittest.SkipTest(f"Navegador indisponível para o Playwright: {erro}")

    def _fixture_setup(self):
        for alias, copia in self._copia_serializada.items():
            if copia is not None and not hasattr(connections[alias], "_test_serialized_contents"):
                connections[alias]._test_serialized_contents = copia
        super()._fixture_setup()

    @classmethod
    def tearDownClass(cls):
        cls.navegador.close()
        connections.close_all()  # fecha a conexão criada durante o laço do Playwright
        cls.playwright.stop()
        super().tearDownClass()
        if cls._async_anterior is None:
            os.environ.pop("DJANGO_ALLOW_ASYNC_UNSAFE", None)
        else:
            os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = cls._async_anterior

    def setUp(self):
        self.ap = Apartamento.objects.get(bloco="A", numero="101")
        self.ana = Usuario.objects.create_user("ana@ga.ita.br", SENHA, nome="Ana Souza", apartamento=self.ap)
        self.ze = Usuario.objects.create_user("ze@ga.ita.br", SENHA, nome="José Zelador", perfil=Usuario.ZELADOR)
        self.ivonete = Usuario.objects.create_superuser("ivonete@ga.ita.br", SENHA, nome="Ivonete")
        self.contextos = []

    def tearDown(self):
        for contexto in self.contextos:
            contexto.close()

    # ---- utilitários -------------------------------------------------------
    def nova_pagina(self, **opcoes):
        contexto = self.navegador.new_context(base_url=self.live_server_url, locale="pt-BR", **opcoes)
        self.contextos.append(contexto)
        pagina = contexto.new_page()
        pagina.set_default_timeout(15000)
        pagina.on("dialog", lambda dialogo: dialogo.accept())  # confirma o "check"
        return pagina

    def entrar(self, pagina, usuario):
        """Login pela própria tela de login, como o usuário faria."""
        pagina.goto("/entrar/")
        pagina.fill("#id_username", usuario.email)
        pagina.fill("#id_password", SENHA)
        pagina.click("button:has-text('Entrar')")
        pagina.wait_for_load_state()

    def sem_rolagem_horizontal(self, pagina):
        return pagina.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")

    def os_atribuida_ao_ze(self):
        os_ = OrdemServicoService.abrir_os({
            "categoria": "ELETRICA",
            "descricao": "A tomada ao lado da cama parou de funcionar.",
            "disponibilidade": "Seg a sex, depois das 18h",
        }, self.ana)
        OrdemServicoService.categorizar(os_, "ELETRICA", self.ivonete)
        OrdemServicoService.atribuir(os_, self.ze, self.ivonete)
        return os_
