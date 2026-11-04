"""
Testes da troca de apartamento pelo morador (comum de um ano para o outro).

    docker compose exec web python manage.py test zeladoria.tests.test_mudanca_apartamento -v 2
"""
from django.urls import reverse

from zeladoria.models import Apartamento, MudancaApartamento, OrdemServico, Usuario

from .base import SENHA, CenarioTestCase


class MudancaApartamentoTests(CenarioTestCase):
    def mudar(self, bloco="C", numero="305", senha=SENHA, **kwargs):
        dados = {"bloco": bloco, "numero": numero, "senha": senha}
        return self.client.post(reverse("meu_apartamento"), dados, **kwargs)

    def test_morador_muda_de_apartamento(self):
        """CT-A27 (RF17): o morador troca de apartamento e a troca fica registrada."""
        self.entrar(self.ana)
        resp = self.mudar(follow=True)
        self.assertRedirects(resp, reverse("minhas_os"))
        self.assertContains(resp, "Apartamento atualizado para C-305")
        self.ana.refresh_from_db()
        novo = Apartamento.objects.get(bloco="C", numero="305")
        self.assertEqual(self.ana.apartamento, novo)
        registro = MudancaApartamento.objects.get(usuario=self.ana)
        self.assertEqual(
            (registro.apartamento_anterior, registro.apartamento_novo, registro.alterado_por),
            (self.ap_a101, novo, self.ana),
        )

    def test_os_antigas_ficam_no_apartamento_antigo(self):
        """CT-A28 (RF02, RF14): OS antigas continuam no apartamento antigo e visíveis ao morador; as novas vão para o novo."""
        antiga = self.abrir_os_para(self.ana)
        self.entrar(self.ana)
        self.mudar()
        antiga.refresh_from_db()
        self.assertEqual(antiga.apartamento, self.ap_a101)
        self.client.post(reverse("abrir_os"), self.dados_os())
        nova = OrdemServico.objects.exclude(pk=antiga.pk).get()
        self.assertEqual(str(nova.apartamento), "C-305")
        resp = self.client.get(reverse("minhas_os"))
        self.assertEqual(set(resp.context["ordens"]), {antiga, nova})
        self.assertEqual(self.client.get(reverse("detalhe_os", args=[antiga.protocolo])).status_code, 200)

    def test_senha_errada_nao_muda(self):
        """CT-A29 (RNF04): sem a senha correta, o apartamento não muda."""
        self.entrar(self.ana)
        resp = self.mudar(senha="errada")
        self.assertTrue(resp.context["form"].has_error("senha"))
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.apartamento, self.ap_a101)
        self.assertFalse(MudancaApartamento.objects.exists())

    def test_mesmo_apartamento_ou_inexistente_e_recusado(self):
        """CT-A30 (RF17): escolher o próprio apartamento ou um que não existe é recusado."""
        self.entrar(self.ana)
        for bloco, numero in (("A", "101"), ("A", "143"), ("J", "101")):
            with self.subTest(apartamento=f"{bloco}-{numero}"):
                resp = self.mudar(bloco=bloco, numero=numero)
                self.assertEqual(resp.status_code, 200)
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.apartamento, self.ap_a101)
        self.assertFalse(MudancaApartamento.objects.exists())

    def test_formulario_ja_vem_com_o_apartamento_atual(self):
        """CT-A31 (RNF02): a página mostra o apartamento atual e já lista os números do bloco dele."""
        self.entrar(self.ana)
        resp = self.client.get(reverse("meu_apartamento"))
        self.assertContains(resp, "A-101")
        form = resp.context["form"]
        self.assertEqual(form.initial["bloco"], "A")
        opcoes = [v for v, _ in form.fields["numero"].widget.choices if v]
        self.assertEqual(opcoes, [str(n) for n in range(101, 143)])

    def test_so_morador_acessa(self):
        """CT-A32 (RNF05): zelador e coordenação recebem 403; sem login, vai para o login."""
        for usuario in (self.ze, self.ivonete):
            self.entrar(usuario)
            self.assertEqual(self.client.get(reverse("meu_apartamento")).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("meu_apartamento")).status_code, 302)

    def test_troca_pela_coordenacao_no_admin_tambem_e_registrada(self):
        """CT-A33 (RF17): mudar o apartamento de um morador no Admin gera o registro com a coordenação como autora."""
        self.entrar(self.ivonete)
        novo = Apartamento.objects.get(bloco="D", numero="205")
        url = reverse("admin:zeladoria_usuario_change", args=[self.bruno.pk])
        resp = self.client.post(url, {
            "email": self.bruno.email, "nome": self.bruno.nome, "perfil": "MORADOR",
            "apartamento": novo.pk, "ativo": "on",
            "mudancas_apartamento-TOTAL_FORMS": 0, "mudancas_apartamento-INITIAL_FORMS": 0,
        })
        self.assertEqual(resp.status_code, 302, getattr(resp, "context", None) and resp.context["adminform"].form.errors)
        self.bruno.refresh_from_db()
        self.assertEqual(self.bruno.apartamento, novo)
        registro = MudancaApartamento.objects.get(usuario=self.bruno)
        self.assertEqual((registro.apartamento_anterior, registro.alterado_por), (self.ap_b202, self.ivonete))
        self.assertEqual(
            self.client.get(reverse("admin:zeladoria_mudancaapartamento_changelist")).status_code, 200
        )
