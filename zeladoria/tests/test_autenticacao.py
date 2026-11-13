"""
Testes de integração de autenticação e cadastro (T04, T05, T10).

    docker compose exec web python manage.py test zeladoria.tests.test_autenticacao -v 2
"""
from django.urls import reverse

from zeladoria.models import Apartamento, Usuario

from .base import SENHA, CenarioTestCase


class LoginTests(CenarioTestCase):
    def test_login_valido_morador_vai_para_minhas_os(self):
        """CT-A01 (RF17, RNF04): morador entra e cai na tela Minhas OS."""
        resp = self.client.post(reverse("login"), {"username": "ana@ga.ita.br", "password": SENHA}, follow=True)
        self.assertRedirects(resp, reverse("minhas_os"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.ana.pk)

    def test_login_valido_coordenacao_vai_para_o_painel(self):
        """CT-A02 (RF17, RF03): coordenação entra e cai no painel, com acesso aos cadastros."""
        resp = self.client.post(reverse("login"), {"username": "ivonete@ga.ita.br", "password": SENHA}, follow=True)
        self.assertRedirects(resp, reverse("painel_coordenacao"))
        self.assertContains(resp, reverse("admin:index"))

    def test_email_nao_diferencia_maiusculas(self):
        """CT-A03 (RNF04): o e-mail é aceito com letras maiúsculas."""
        resp = self.client.post(reverse("login"), {"username": "ANA@GA.ITA.BR", "password": SENHA})
        self.assertEqual(resp.status_code, 302)

    def test_senha_errada_e_email_inexistente_tem_a_mesma_mensagem(self):
        """CT-A04 (RNF04): a mensagem de erro não revela se o e-mail existe."""
        r1 = self.client.post(reverse("login"), {"username": "ana@ga.ita.br", "password": "errada"})
        r2 = self.client.post(reverse("login"), {"username": "ninguem@ga.ita.br", "password": "errada"})
        for resp in (r1, r2):
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, "E-mail ou senha incorretos.")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_usuario_desativado_nao_entra(self):
        """CT-A05 (RNF04): conta desativada pela coordenação não consegue entrar."""
        self.ana.ativo = False
        self.ana.save()
        resp = self.client.post(reverse("login"), {"username": "ana@ga.ita.br", "password": SENHA})
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_paginas_internas_exigem_login(self):
        """CT-A06 (RNF04): sem login, páginas internas redirecionam para o login."""
        for nome, args in [("inicio", []), ("minhas_os", []), ("abrir_os", []), ("detalhe_os", ["H8-AAAAAA"])]:
            with self.subTest(pagina=nome):
                url = reverse(nome, args=args)
                resp = self.client.get(url)
                self.assertRedirects(resp, f"{reverse('login')}?next={url}", fetch_redirect_response=False)

    def test_logout_encerra_a_sessao(self):
        """CT-A07 (RNF04): após sair, a página interna volta a exigir login."""
        self.entrar(self.ana)
        self.client.post(reverse("logout"))
        resp = self.client.get(reverse("minhas_os"))
        self.assertEqual(resp.status_code, 302)

    def test_senha_guardada_em_hash(self):
        """CT-A08 (RNF04): a senha não é gravada em texto puro."""
        self.assertNotEqual(self.ana.password, SENHA)
        self.assertTrue(self.ana.check_password(SENHA))


class CadastroMoradorTests(CenarioTestCase):
    def dados(self, **extra):
        d = {
            "nome": "Daniela Reis",
            "email": "daniela@ga.ita.br",
            "celular": "(12) 99876-5432",
            "bloco": "A",
            "numero": "101",
            "password1": SENHA,
            "password2": SENHA,
        }
        d.update(extra)
        return d

    def test_cadastro_cria_morador_e_entra(self):
        """CT-A09 (RF17): cadastro cria conta de MORADOR vinculada ao apartamento escolhido e já entra."""
        resp = self.client.post(reverse("cadastro"), self.dados(), follow=True)
        self.assertRedirects(resp, reverse("minhas_os"))
        nova = Usuario.objects.get(email="daniela@ga.ita.br")
        self.assertEqual(nova.perfil, Usuario.MORADOR)
        self.assertEqual(nova.apartamento, self.ap_a101)

    def test_cadastro_nao_permite_escolher_perfil(self):
        """CT-A10 (RNF05): enviar perfil=COORDENACAO no formulário não eleva o acesso."""
        self.client.post(reverse("cadastro"), self.dados(perfil="COORDENACAO"))
        self.assertEqual(Usuario.objects.get(email="daniela@ga.ita.br").perfil, Usuario.MORADOR)

    def test_email_repetido_e_recusado(self):
        """CT-A11 (RF17): e-mail já cadastrado (mesmo com maiúsculas) é recusado."""
        resp = self.client.post(reverse("cadastro"), self.dados(email="ANA@ga.ita.br"))
        self.assertContains(resp, "Já existe uma conta com este e-mail.")

    def test_bloco_e_numero_obrigatorios(self):
        """CT-A12 (RF17, RF01): sem bloco ou sem número, a conta não é criada."""
        for campo in ("bloco", "numero"):
            with self.subTest(campo=campo):
                resp = self.client.post(reverse("cadastro"), self.dados(**{campo: ""}))
                self.assertTrue(resp.context["form"].has_error(campo))
        self.assertFalse(Usuario.objects.filter(email="daniela@ga.ita.br").exists())

    def test_apartamento_nao_cadastrado_e_recusado(self):
        """CT-A18 (RF17): par (bloco, número) que não existe é recusado e nada é criado."""
        total = Apartamento.objects.count()
        for bloco, numero in (("A", "143"), ("B", "101"), ("C", "331"), ("D", "109")):
            with self.subTest(apartamento=f"{bloco}-{numero}"):
                resp = self.client.post(reverse("cadastro"), self.dados(bloco=bloco, numero=numero))
                self.assertTrue(resp.context["form"].has_error("numero"))
        self.assertEqual(Apartamento.objects.count(), total)
        self.assertFalse(Usuario.objects.filter(email="daniela@ga.ita.br").exists())

    def test_bloco_sem_apartamentos_e_recusado(self):
        """CT-A20 (RF17): bloco fora da lista (ex.: J) é recusado."""
        for bloco in ("J", "a", "AA"):
            with self.subTest(bloco=bloco):
                resp = self.client.post(reverse("cadastro"), self.dados(bloco=bloco))
                self.assertTrue(resp.context["form"].has_error("bloco"))

    def test_numeros_oferecidos_conforme_o_bloco(self):
        """CT-A21 (RF17, RNF02): a lista de números depende do bloco escolhido."""
        resp = self.client.get(reverse("cadastro"))
        por_bloco = resp.context["form"].apartamentos_por_bloco
        self.assertEqual(sorted(por_bloco), list("ABCDEFGHI"))
        self.assertEqual(por_bloco["D"], [str(n) for n in [*range(101, 109), *range(201, 209)]])
        self.assertContains(resp, 'id="apartamentos-por-bloco"')
        # Sem JavaScript: ao reenviar com erro, a lista vem só com os números do bloco.
        resp = self.client.post(reverse("cadastro"), self.dados(bloco="C", numero=""))
        opcoes = [v for v, _ in resp.context["form"].fields["numero"].widget.choices if v]
        self.assertEqual(opcoes, [str(n) for n in range(301, 331)])

    def test_email_fora_do_ga_e_recusado(self):
        """CT-A24 (RF17, RNF05): só e-mails @ga.ita.br podem criar conta de morador."""
        for email in ("aluno@gmail.com", "aluno@ita.br", "aluno@hotmail.com"):
            with self.subTest(email=email):
                resp = self.client.post(reverse("cadastro"), self.dados(email=email))
                self.assertTrue(resp.context["form"].has_error("email"))
                self.assertContains(resp, "e-mail institucional")
        self.assertEqual(Usuario.objects.filter(perfil=Usuario.MORADOR).count(), 2)

    def test_truques_de_dominio_sao_recusados(self):
        """CT-A25 (RNF05): domínios parecidos com o institucional não passam."""
        for email in ("aluno@ga.ita.br.exemplo.com", "aluno@xga.ita.br", "ga.ita.br@gmail.com"):
            with self.subTest(email=email):
                resp = self.client.post(reverse("cadastro"), self.dados(email=email))
                self.assertTrue(resp.context["form"].has_error("email"))

    def test_dominio_com_maiusculas_e_outros_dominios_configurados(self):
        """CT-A26 (RF17): "@GA.ITA.BR" é aceito; a lista de domínios vem da configuração."""
        resp = self.client.post(reverse("cadastro"), self.dados(email="Daniela@GA.ITA.BR"))
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(Usuario.objects.filter(email="daniela@ga.ita.br").exists())
        self.client.logout()
        with self.settings(ZELAH8_DOMINIOS_EMAIL=["ga.ita.br", "ita.br"]):
            resp = self.client.post(reverse("cadastro"), self.dados(email="prof@ita.br"))
            self.assertEqual(resp.status_code, 302)

    def test_celular_obrigatorio_no_cadastro(self):
        """CT-A34 (RF17): sem celular, a conta de morador não é criada."""
        resp = self.client.post(reverse("cadastro"), self.dados(celular=""))
        self.assertTrue(resp.context["form"].has_error("celular"))
        self.assertFalse(Usuario.objects.filter(email="daniela@ga.ita.br").exists())

    def test_formatos_de_celular_aceitos(self):
        """CT-A35 (RF17): formatos comuns de digitação são aceitos e gravados como +55DDDNÚMERO."""
        for i, digitado in enumerate(("(12) 99876-5432", "12998765432", "+55 12 99876-5432", "55 (12) 9 9876 5432")):
            with self.subTest(celular=digitado):
                email = f"aluno{i}@ga.ita.br"
                self.client.logout()
                self.client.post(reverse("cadastro"), self.dados(email=email, celular=digitado))
                conta = Usuario.objects.get(email=email)
                self.assertEqual(conta.celular, "+5512998765432")
                self.assertEqual(conta.celular_formatado, "(12) 99876-5432")
                self.assertEqual(conta.link_whatsapp, "https://wa.me/5512998765432")

    def test_celular_invalido_e_recusado(self):
        """CT-A36 (RF17): fixo, número incompleto, DDD inexistente ou letras são recusados (valor-limite)."""
        for digitado in ("(12) 3456-7890", "12 9876-543", "(00) 99876-5432", "(20) 99876-5432", "12 9abc-54321", "129987654321"):
            with self.subTest(celular=digitado):
                resp = self.client.post(reverse("cadastro"), self.dados(celular=digitado))
                self.assertTrue(resp.context["form"].has_error("celular"))
        self.assertFalse(Usuario.objects.filter(email="daniela@ga.ita.br").exists())

    def test_senha_fraca_e_recusada(self):
        """CT-A13 (RNF04): senha curta ou só numérica é recusada."""
        resp = self.client.post(reverse("cadastro"), self.dados(password1="123", password2="123"))
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Usuario.objects.filter(email="daniela@ga.ita.br").exists())


class AdminAcessoTests(CenarioTestCase):
    def test_coordenacao_acessa_cadastros(self):
        """CT-A14 (RF17): coordenação acessa os cadastros do Admin."""
        self.entrar(self.ivonete)
        for url in ["admin:index", "admin:zeladoria_apartamento_changelist",
                    "admin:zeladoria_usuario_changelist", "admin:zeladoria_material_changelist",
                    "admin:zeladoria_ordemservico_changelist"]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(reverse(url)).status_code, 200)

    def test_morador_e_zelador_nao_acessam_admin(self):
        """CT-A15 (RNF05): morador e zelador são barrados no Admin."""
        for usuario in (self.ana, self.ze):
            with self.subTest(perfil=usuario.perfil):
                self.client.force_login(usuario)
                resp = self.client.get(reverse("admin:zeladoria_usuario_changelist"))
                self.assertEqual(resp.status_code, 302)
                self.assertIn(reverse("admin:login"), resp.url)

    def test_admin_exige_apartamento_para_morador(self):
        """CT-A16 (RF17): no Admin, morador sem apartamento não é salvo."""
        self.entrar(self.ivonete)
        resp = self.client.post(reverse("admin:zeladoria_usuario_add"), {
            "nome": "Eva", "email": "eva@ga.ita.br", "perfil": "MORADOR",
            "password1": SENHA, "password2": SENHA,
        })
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Usuario.objects.filter(email="eva@ga.ita.br").exists())

    def test_admin_busca_apartamento_como_aparece_na_tela(self):
        """CT-A22 (RF17, RNF02): no Admin, "D-2" encontra os apartamentos D-201 a D-208."""
        self.entrar(self.ivonete)
        resp = self.client.get(reverse("admin:autocomplete"), {
            "app_label": "zeladoria", "model_name": "usuario", "field_name": "apartamento", "term": "D-2",
        })
        textos = [r["text"] for r in resp.json()["results"]]
        self.assertEqual(textos, [f"D-{n}" for n in range(201, 209)])

    def test_coordenacao_ve_whatsapp_do_morador(self):
        """CT-A37 (RF17): no Admin, a coordenação vê o celular com o link do WhatsApp, na ficha e na OS."""
        self.ana.celular = "+5512998765432"
        self.ana.save()
        os_ = self.abrir_os_para(self.ana)
        self.entrar(self.ivonete)
        link = 'href="https://wa.me/5512998765432"'
        self.assertContains(self.client.get(reverse("admin:zeladoria_usuario_changelist")), link)
        self.assertContains(self.client.get(reverse("admin:zeladoria_usuario_change", args=[self.ana.pk])), link)
        self.assertContains(self.client.get(reverse("admin:zeladoria_ordemservico_change", args=[os_.pk])), link)

    def test_celular_nao_aparece_para_zelador_nem_outros_moradores(self):
        """CT-A38 (RNF05): o celular do morador não aparece nas telas de zelador nem de outros perfis."""
        self.ana.celular = "+5512998765432"
        self.ana.save()
        os_ = self.abrir_os_para(self.ana)
        os_.zelador = self.ze
        os_.save()
        self.entrar(self.ze)
        resp = self.client.get(reverse("detalhe_os", args=[os_.protocolo]))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, "99876")
        self.assertNotContains(resp, "wa.me")

    def test_admin_valida_celular_quando_preenchido(self):
        """CT-A39 (RF17): no Admin o celular é opcional, mas se preenchido precisa ser válido."""
        self.entrar(self.ivonete)
        campos = {"nome": "Zé Novo", "email": "zenovo@ga.ita.br", "perfil": "ZELADOR",
                  "password1": SENHA, "password2": SENHA}
        resp = self.client.post(reverse("admin:zeladoria_usuario_add"), {**campos, "celular": "1234"})
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Usuario.objects.filter(email="zenovo@ga.ita.br").exists())
        self.client.post(reverse("admin:zeladoria_usuario_add"), {**campos, "celular": "(12) 98888-7777"})
        self.assertEqual(Usuario.objects.get(email="zenovo@ga.ita.br").celular, "+5512988887777")

    def test_admin_cria_os_com_protocolo_e_historico(self):
        """CT-A17 (RF02, RF07, DEF-05): OS criada no Admin recebe protocolo e histórico; no Admin o status é só leitura.

        Passos: criar a OS pelo Admin enviando status=EM_ANDAMENTO e um zelador; depois editar a OS enviando status=CONCLUIDO.
        Esperado: a OS nasce RECEBIDO, sem zelador, com 1 registro de histórico de autoria da coordenação; a edição salva os demais campos, mas não muda o status nem grava histórico (o ciclo de status passa pela máquina de estados, RF07).
        """
        self.entrar(self.ivonete)
        campos = {
            "apartamento": self.ap_a101.pk, "solicitante": self.ana.pk, "origem": "MORADOR",
            "categoria": "ELETRICA", "prioridade": "ALTA", "status": "EM_ANDAMENTO", "zelador": self.ze.pk,
            "descricao": "Disjuntor desarmando", "disponibilidade": "Manhã",
            "historicos-TOTAL_FORMS": 0, "historicos-INITIAL_FORMS": 0,
        }
        self.client.post(reverse("admin:zeladoria_ordemservico_add"), campos)
        from zeladoria.models import OrdemServico
        os_ = OrdemServico.objects.get()
        self.assertTrue(os_.protocolo.startswith("H8-"))
        self.assertEqual((os_.status, os_.zelador), ("RECEBIDO", None))
        primeiro = os_.historicos.get()
        self.assertEqual((primeiro.status_anterior, primeiro.status_novo, primeiro.alterado_por),
                         (None, "RECEBIDO", self.ivonete))

        campos.update(status="CONCLUIDO", disponibilidade="Tarde", **{
            "historicos-TOTAL_FORMS": 1, "historicos-INITIAL_FORMS": 1,
            "historicos-0-id": primeiro.pk, "historicos-0-ordem_servico": os_.pk,
        })
        resp = self.client.post(reverse("admin:zeladoria_ordemservico_change", args=[os_.pk]), campos)
        self.assertEqual(resp.status_code, 302)
        os_.refresh_from_db()
        self.assertEqual((os_.status, os_.disponibilidade, os_.concluida_em), ("RECEBIDO", "Tarde", None))
        self.assertEqual(os_.historicos.count(), 1)
        # A tela de edição leva à tela da OS, onde ficam as ações do ciclo de status.
        resp = self.client.get(reverse("admin:zeladoria_ordemservico_change", args=[os_.pk]))
        self.assertContains(resp, reverse("detalhe_os", args=[os_.protocolo]))
