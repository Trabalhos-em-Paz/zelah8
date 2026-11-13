"""
Testes da OS aberta por terceiro (RF12 — incremento 3).

    docker compose exec web python manage.py test zeladoria.tests.test_terceiros -v 2
"""
from django.core.exceptions import ValidationError
from django.urls import reverse

from zeladoria.dominio import Origem, Prioridade, StatusOS
from zeladoria.models import OrdemServico

from .base import CenarioTestCase


class OSDeTerceiroTests(CenarioTestCase):
    def dados(self, **extra):
        dados = {
            "apartamento": "b-202",
            "nome_terceiro": "  Maria, faxineira do bloco B ",
            "categoria": "HIDRAULICA",
            "descricao": "Esgoto voltando pelo ralo do banheiro.",
            "disponibilidade": "Qualquer horário, a chave está na portaria",
            "prioridade": "",
        }
        dados.update(extra)
        return dados

    def test_coordenacao_registra_os_relatada_por_terceiro(self):
        """CT-T01 (RF12, RF02, RF06): a coordenação registra a OS relatada pela faxineira, com origem Terceiro e o nome de quem relatou.

        Passos: a Ivonete preenche "Nova OS" com o apartamento "b-202", quem relatou, categoria, descrição e disponibilidade, sem escolher prioridade.
        Esperado: OS RECEBIDO no B-202, origem TERCEIRO, nome sem espaços nas pontas, sem solicitante, prioridade sugerida (imediata, esgoto), histórico de autoria da Ivonete; o painel marca "Terceiro" e o detalhe mostra quem relatou.
        """
        self.entrar(self.ivonete)
        resp = self.client.post(reverse("nova_os_terceiro"), self.dados(), follow=True)
        os_ = OrdemServico.objects.get()
        self.assertRedirects(resp, reverse("detalhe_os", args=[os_.protocolo]))
        self.assertContains(resp, "relatada por Maria, faxineira do bloco B")
        self.assertEqual(
            (os_.apartamento, os_.origem, os_.nome_terceiro, os_.solicitante, os_.status, os_.prioridade),
            (self.ap_b202, Origem.TERCEIRO, "Maria, faxineira do bloco B", None, StatusOS.RECEBIDO, Prioridade.IMEDIATA),
        )
        self.assertEqual(os_.historicos.get().alterado_por, self.ivonete)
        self.assertContains(resp, "(terceiro)")
        self.assertContains(self.client.get(reverse("painel_coordenacao")), "selo--neutro")

    def test_validacao_e_acesso(self):
        """CT-T02 (RF12, RNF05): sem quem relatou ou com apartamento inexistente nada é criado; só a coordenação registra; o morador da unidade não vê a OS de terceiro.

        Passos: enviar sem "Quem relatou" e com apartamento "B-999"; morador e zelador abrem "Nova OS"; registrar uma OS válida e o Bruno (morador do B-202) abrir Minhas OS; criar no model uma OS de terceiro sem nome e uma de morador sem solicitante.
        Esperado: os dois envios inválidos não criam OS; 403 para morador e zelador; a OS não aparece para o Bruno; o model recusa os dois casos na validação.
        """
        self.entrar(self.ivonete)
        for extra in ({"nome_terceiro": "   "}, {"apartamento": "B-999"}):
            with self.subTest(**extra):
                resp = self.client.post(reverse("nova_os_terceiro"), self.dados(**extra))
                self.assertEqual(resp.status_code, 200)
                self.assertTrue(resp.context["form"].errors)
        self.assertFalse(OrdemServico.objects.exists())

        for usuario in (self.bruno, self.ze):
            self.entrar(usuario)
            self.assertEqual(self.client.get(reverse("nova_os_terceiro")).status_code, 403)
        self.entrar(self.ivonete)
        # follow=True consome a mensagem de sucesso, que fica no cookie do cliente de teste.
        self.client.post(reverse("nova_os_terceiro"), self.dados(), follow=True)
        os_ = OrdemServico.objects.get()
        self.entrar(self.bruno)
        self.assertNotContains(self.client.get(reverse("minhas_os")), os_.protocolo)
        self.assertEqual(self.client.get(reverse("detalhe_os", args=[os_.protocolo])).status_code, 404)

        base = dict(protocolo="H8-VALID2", apartamento=self.ap_a101, categoria="ELETRICA", prioridade="MEDIA",
                    status="RECEBIDO", descricao="Lâmpada queimada no corredor", disponibilidade="Manhã")
        for invalida, campo in ((OrdemServico(origem="TERCEIRO", nome_terceiro=" ", **base), "nome_terceiro"),
                                (OrdemServico(origem="MORADOR", **base), "solicitante")):
            with self.subTest(campo=campo):
                with self.assertRaises(ValidationError) as erro:
                    invalida.full_clean()
                self.assertIn(campo, erro.exception.message_dict)
