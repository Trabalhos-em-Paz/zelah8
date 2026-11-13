"""
Testes das observações na OS (RF10 — incremento 2).

    docker compose exec web python manage.py test zeladoria.tests.test_observacoes -v 2
"""
from django.urls import reverse

from zeladoria.models import Observacao
from zeladoria.servicos import OrdemServicoService

from .base import CenarioTestCase


class ObservacoesTests(CenarioTestCase):
    JSON = {"HTTP_ACCEPT": "application/json"}

    def setUp(self):
        self.os_ = self.abrir_os_para(self.ana)
        OrdemServicoService.categorizar(self.os_, "HIDRAULICA", self.ivonete)
        OrdemServicoService.atribuir(self.os_, self.ze, self.ivonete)
        self.url = reverse("adicionar_observacao", args=[self.os_.protocolo])

    def test_quem_ve_a_os_registra_e_le_observacoes(self):
        """CT-N01 (RF10): morador, zelador atribuído e coordenação registram observações e todos as leem na tela da OS.

        Passos: a Ana, o José e a Ivonete enviam uma observação cada; cada um abre a tela da OS.
        Esperado: 3 observações na ordem de envio, com o primeiro nome e o perfil do autor; o histórico de status não muda.
        """
        historicos = self.os_.historicos.count()
        textos = {self.ana: "Estarei em casa a partir das 19h.", self.ze: "Precisa trocar o sifão.",
                  self.ivonete: "Sifão comprado, retirar na coordenação."}
        for autor, texto in textos.items():
            self.entrar(autor)
            resp = self.client.post(self.url, {"texto": texto}, follow=True)
            self.assertContains(resp, "Observação registrada.")
        self.assertEqual(list(self.os_.observacoes.order_by("id").values_list("texto", flat=True)), list(textos.values()))
        for usuario, nome in ((self.ana, "detalhe_os"), (self.ze, "detalhe_os_zelador"), (self.ivonete, "detalhe_os")):
            self.entrar(usuario)
            resp = self.client.get(reverse(nome, args=[self.os_.protocolo]))
            for texto in textos.values():
                self.assertContains(resp, texto)
            self.assertContains(resp, "(zelador)")
        self.assertEqual(self.os_.historicos.count(), historicos)

    def test_validacao_e_acesso(self):
        """CT-N02 (RF10, RNF05): observação vazia ou longa demais é recusada; quem não vê a OS não comenta; HTML é exibido como texto.

        Passos: enviar texto vazio, só espaços e com 1001 caracteres; o Bruno e o Carlos enviam na OS da Ana; a Ana envia um texto com <script>.
        Esperado: os três textos inválidos são recusados; Bruno e Carlos recebem 404; o <script> aparece escapado na página.
        """
        self.entrar(self.ana)
        for texto in ("", "   ", "x" * 1001):
            with self.subTest(tamanho=len(texto)):
                self.client.post(self.url, {"texto": texto})
        self.assertFalse(Observacao.objects.exists())
        for intruso in (self.bruno, self.carlos):
            self.entrar(intruso)
            self.assertEqual(self.client.post(self.url, {"texto": "Olá"}).status_code, 404)
        self.entrar(self.ana)
        self.client.post(self.url, {"texto": "<script>alert('x')</script>"})
        resp = self.client.get(reverse("detalhe_os", args=[self.os_.protocolo]))
        self.assertNotContains(resp, "<script>alert")
        self.assertContains(resp, "&lt;script&gt;alert")

    def test_observacao_do_zelador_pela_fila_e_em_os_concluida(self):
        """CT-N03 (RF10, RNF03): a observação enviada pela fila com a mesma chave é gravada uma única vez, inclusive com a OS concluída.

        Passos: o José conclui a OS e envia uma observação por JSON duas vezes com a mesma chave.
        Esperado: 200 nas duas respostas (a segunda com repetido=true) e uma única observação gravada.
        """
        OrdemServicoService.concluir(self.os_, self.ze)
        self.entrar(self.ze)
        dados = {"texto": "Troquei o sifão e testei: sem vazamento.", "chave": "0f0e0d0c-0b0a-4908-8706-050403020100"}
        primeira = self.client.post(self.url, dados, **self.JSON)
        segunda = self.client.post(self.url, dados, **self.JSON)
        self.assertEqual((primeira.status_code, segunda.status_code), (200, 200))
        self.assertTrue(segunda.json()["repetido"])
        self.assertEqual(self.os_.observacoes.count(), 1)
