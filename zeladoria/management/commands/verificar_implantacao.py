"""
Verificação automática de um ambiente publicado (T08 — CT-D02, RNF06).

Uso:

    python manage.py verificar_implantacao https://zelah8.onrender.com
    python manage.py verificar_implantacao http://localhost:8000 \\
        --email morador.teste@ga.ita.br --senha "..." --abrir-os

Etapas, na ordem; a primeira que falhar encerra o comando com erro
(código de saída 1), para o deploy ser marcado como quebrado:

1. ``/saude/`` responde 200 com ``{"status": "ok"}`` (aplicação e banco);
2. ``/entrar/`` mostra o formulário de login;
3. com ``--email`` e ``--senha`` (ou ZELAH8_VERIFICAR_EMAIL e
   ZELAH8_VERIFICAR_SENHA), entra no sistema como um usuário de verdade;
4. com ``--abrir-os`` (conta de morador), abre uma OS identificada como
   verificação automática e confere o protocolo gerado.

Usa só a biblioteca padrão (urllib), para rodar em qualquer máquina com o
projeto, sem dependências extras. Não use --abrir-os na produção definitiva:
a OS criada é real (a coordenação pode recusá-la).
"""
import http.cookiejar
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from django.core.management.base import BaseCommand, CommandError

DESCRICAO_VERIFICACAO = (
    "[Verificação automática do deploy] OS aberta pelo comando verificar_implantacao. "
    "Não é preciso visitar o apartamento; a coordenação pode recusá-la."
)


class Command(BaseCommand):
    help = "Verifica um ambiente publicado: saúde, login e, opcionalmente, abertura de OS."

    def add_arguments(self, parser):
        parser.add_argument("url", help="Endereço base do sistema, ex.: https://zelah8.onrender.com")
        parser.add_argument("--email", default=os.environ.get("ZELAH8_VERIFICAR_EMAIL", ""))
        parser.add_argument("--senha", default=os.environ.get("ZELAH8_VERIFICAR_SENHA", ""))
        parser.add_argument("--abrir-os", action="store_true", help="Abre uma OS de verificação (conta de morador).")
        parser.add_argument(
            "--tempo-limite", type=float, default=60.0,
            help="Segundos de espera por resposta (o plano gratuito do Render leva ~1 min para acordar).",
        )

    # ------------------------------------------------------------------ http
    def _pedir(self, caminho, dados=None, referer=None):
        """GET (ou POST, se houver dados) seguindo redirecionamentos; devolve (url_final, status, corpo)."""
        url = self.base + caminho
        corpo = urllib.parse.urlencode(dados).encode() if dados is not None else None
        pedido = urllib.request.Request(url, data=corpo)
        if referer:
            # O Django exige Referer/Origin coerentes no POST sob HTTPS (proteção CSRF).
            pedido.add_header("Referer", referer)
            pedido.add_header("Origin", self.base)
        try:
            with self.abridor.open(pedido, timeout=self.tempo) as resposta:
                return resposta.geturl(), resposta.status, resposta.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as erro:
            return erro.geturl(), erro.code, erro.read().decode("utf-8", "replace")
        except (urllib.error.URLError, OSError) as erro:
            raise CommandError(f"Sem resposta de {url}: {erro}")

    @staticmethod
    def _token_csrf(html):
        achado = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', html)
        if not achado:
            raise CommandError("A página não trouxe o token CSRF do formulário.")
        return achado.group(1)

    def _ok(self, texto):
        self.stdout.write(self.style.SUCCESS(f"ok  {texto}"))

    # --------------------------------------------------------------- etapas
    def handle(self, *args, **opcoes):
        self.base = opcoes["url"].rstrip("/")
        self.tempo = opcoes["tempo_limite"]
        self.abridor = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )
        self.abridor.addheaders = [("User-Agent", "ZelaH8-verificar-implantacao/1.0")]

        # 1. Saúde da aplicação e do banco.
        _, status, corpo = self._pedir("/saude/")
        try:
            saude = json.loads(corpo)
        except ValueError:
            saude = {}
        if status != 200 or saude.get("status") != "ok":
            raise CommandError(f"/saude/ respondeu {status}: {corpo[:200]}")
        self._ok("aplicação e banco respondendo (/saude/)")

        # 2. Página de login.
        url_login, status, html = self._pedir("/entrar/")
        if status != 200 or 'name="username"' not in html:
            raise CommandError(f"/entrar/ respondeu {status} sem o formulário de login.")
        self._ok("página de login disponível (/entrar/)")

        email, senha = opcoes["email"].strip(), opcoes["senha"]
        if not (email and senha):
            if opcoes["abrir_os"]:
                raise CommandError("--abrir-os precisa de --email e --senha de uma conta de morador.")
            self.stdout.write("Login não verificado: informe --email e --senha para incluir essa etapa.")
            return

        # 3. Login de verdade, pelo formulário.
        url_final, status, html = self._pedir("/entrar/", {
            "csrfmiddlewaretoken": self._token_csrf(html),
            "username": email,
            "password": senha,
        }, referer=url_login)
        if status != 200 or urllib.parse.urlparse(url_final).path == "/entrar/":
            raise CommandError("O login falhou: confira o e-mail e a senha da conta de verificação.")
        self._ok(f"login como {email} (caiu em {urllib.parse.urlparse(url_final).path})")

        if not opcoes["abrir_os"]:
            return

        # 4. Abertura de OS pelo morador (RF01, RF02).
        url_form, status, html = self._pedir("/os/nova/")
        if status != 200:
            raise CommandError(f"/os/nova/ respondeu {status}: a conta precisa ser de morador com apartamento.")
        url_final, status, html = self._pedir("/os/nova/", {
            "csrfmiddlewaretoken": self._token_csrf(html),
            "categoria": "OUTROS",
            "descricao": DESCRICAO_VERIFICACAO,
            "disponibilidade": "Não é necessário visitar",
        }, referer=url_form)
        achado = re.search(r"/os/(H8-[A-Z0-9]{6})/", urllib.parse.urlparse(url_final).path + "/")
        if status != 200 or not achado:
            raise CommandError(f"A abertura de OS não chegou ao protocolo (status {status}, {url_final}).")
        self._ok(f"OS de verificação aberta com o protocolo {achado.group(1)}")
