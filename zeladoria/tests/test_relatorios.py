"""
Testes dos relatórios de OS (RF18 — incremento 3).

    docker compose exec web python manage.py test zeladoria.tests.test_relatorios -v 2

O cenário usa datas fixas em outubro de 2026, para que cada número do
relatório possa ser conferido à mão:

    OS   abertura     apto   categoria   situação                 zelador  atendimento
    os1  05/10 10h    A-101  hidráulica  concluída em 06/10 10h   José     24 h
    os2  10/10 08h    A-101  elétrica    concluída em 12/10 08h   Carlos   48 h
    os3  15/10        B-202  hidráulica  recusada                 —
    os4  20/10        B-202  hidráulica  em andamento             José
    os6  25/10        B-202  elétrica    recebida (terceiro)      —
    os5  20/09        A-101  hidráulica  fora do período
"""
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from zeladoria.models import ConsumoMaterial, Material, OrdemServico
from zeladoria.relatorios import RelatorioService, duracao_legivel
from zeladoria.servicos import MaterialService, OrdemServicoService

from .base import CenarioTestCase

OUTUBRO = (date(2026, 10, 1), date(2026, 10, 31))


def quando(dia, hora=9, mes=10):
    return timezone.make_aware(datetime(2026, mes, dia, hora, 0))


class RelatorioTestCase(CenarioTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        S = OrdemServicoService
        coord = cls.ivonete

        def nova(morador, categoria, aberta_em, descricao="Problema para o relatório de teste."):
            os_ = S.abrir_os(cls.dados_os(categoria=categoria, descricao=descricao), morador)
            OrdemServico.objects.filter(pk=os_.pk).update(aberta_em=aberta_em)
            return os_

        def atender(os_, zelador):
            S.categorizar(os_, os_.categoria, coord)
            S.atribuir(os_, zelador, coord)

        cls.os1 = nova(cls.ana, "HIDRAULICA", quando(5, 10))
        atender(cls.os1, cls.ze)
        cls.lampada = Material.objects.create(nome="Lâmpada LED 9 W", unidade_medida="un")
        MaterialService.registrar_consumo(cls.os1, cls.lampada, 2, cls.ze)
        ConsumoMaterial.objects.update(registrado_em=quando(6))
        S.concluir(cls.os1, cls.ze)
        OrdemServico.objects.filter(pk=cls.os1.pk).update(concluida_em=quando(6, 10))

        cls.os2 = nova(cls.ana, "ELETRICA", quando(10, 8))
        atender(cls.os2, cls.carlos)
        S.concluir(cls.os2, cls.carlos)
        OrdemServico.objects.filter(pk=cls.os2.pk).update(concluida_em=quando(12, 8))

        cls.os3 = nova(cls.bruno, "HIDRAULICA", quando(15))
        S.recusar(cls.os3, "Não é serviço da zeladoria.", "Procure um técnico externo.", coord)

        cls.os4 = nova(cls.bruno, "HIDRAULICA", quando(20))
        atender(cls.os4, cls.ze)

        cls.os5 = nova(cls.ana, "HIDRAULICA", quando(20, mes=9))

        cls.os6 = S.abrir_os_terceiro(
            {"categoria": "ELETRICA", "descricao": "Lâmpada do corredor queimada.", "disponibilidade": "Manhã"},
            cls.ap_b202, "Maria (faxineira)", coord)
        OrdemServico.objects.filter(pk=cls.os6.pk).update(aberta_em=quando(25))


class RelatorioServiceTests(RelatorioTestCase):
    def test_indicadores_e_distribuicoes(self):
        """CT-R01 (RF18): o relatório do período traz totais, tempo médio e distribuições por status, categoria, prioridade, bloco, origem e zelador.

        Passos: gerar o relatório de 01/10/2026 a 31/10/2026 sobre o cenário de datas fixas.
        Esperado: 5 OS (a de setembro fica de fora), 2 concluídas, 1 recusada, 2 em aberto, tempo médio de 36 h; hidráulica 3 e elétrica 2; bloco B 3 e A 2; 4 de morador e 1 de terceiro; José 2 atribuídas e 1 concluída (24 h), Carlos 1 e 1 (2 dias); B-202 reincidente em hidráulica; 2 lâmpadas consumidas.
        """
        r = RelatorioService.gerar(*OUTUBRO)
        self.assertEqual((r["total"], r["concluidas"], r["recusadas"], r["em_aberto"]), (5, 2, 1, 2))
        self.assertEqual(r["tempo_medio"], "36,0 h")
        status = {linha["codigo"]: linha["total"] for linha in r["por_status"]}
        self.assertEqual(status, {"RECEBIDO": 1, "AGUARDANDO_ANALISE": 0, "EM_ANDAMENTO": 1,
                                  "AGUARDANDO_MATERIAL": 0, "CONCLUIDO": 2, "RECUSADO": 1})
        categorias = {linha["codigo"]: (linha["total"], linha["concluidas"], linha["tempo_medio"]) for linha in r["por_categoria"]}
        self.assertEqual(categorias, {"HIDRAULICA": (3, 1, "24,0 h"), "ELETRICA": (2, 1, "2,0 dias")})
        self.assertEqual([(linha["codigo"], linha["total"]) for linha in r["por_bloco"]], [("A", 2), ("B", 3)])
        self.assertEqual({linha["codigo"]: linha["total"] for linha in r["por_origem"]}, {"MORADOR": 4, "TERCEIRO": 1})
        self.assertEqual([(z["nome"], z["atribuidas"], z["concluidas"], z["tempo_medio"]) for z in r["por_zelador"]],
                         [("Carlos Zelador", 1, 1, "2,0 dias"), ("José Zelador", 2, 1, "24,0 h")])
        self.assertEqual([(x["apartamento"], x["categoria"], x["total"]) for x in r["reincidencias"]],
                         [("B-202", "Hidráulica", 2)])
        self.assertEqual([(c["material__nome"], c["total"]) for c in r["consumo"]], [("Lâmpada LED 9 W", Decimal("2.00"))])
        self.assertEqual(sum(linha["percentual"] for linha in r["por_origem"]), 100)

    def test_duracao_legivel(self):
        """CT-R02 (RF18, RNF02): o tempo de atendimento aparece em minutos, horas ou dias, com vírgula decimal.

        Passos: formatar 45 min, 5 h 30, 50 h e um valor vazio.
        Esperado: "45 min", "5,5 h", "2,1 dias" e "—".
        """
        self.assertEqual(duracao_legivel(timedelta(minutes=45)), "45 min")
        self.assertEqual(duracao_legivel(timedelta(hours=5, minutes=30)), "5,5 h")
        self.assertEqual(duracao_legivel(timedelta(hours=50)), "2,1 dias")
        self.assertEqual(duracao_legivel(None), "—")


class RelatorioTelaTests(RelatorioTestCase):
    def test_tela_periodo_e_acesso(self):
        """CT-R03 (RF18, RNF05): a coordenação escolhe o período na tela; período inválido volta ao padrão com aviso; só a coordenação acessa.

        Passos: abrir /coordenacao/relatorios/ com outubro; com a data final antes da inicial; sem parâmetros; como morador e como zelador.
        Esperado: 5 OS em outubro, com as barras e os números escritos; o período invertido mostra o erro e os últimos 30 dias; sem parâmetros valem os últimos 30 dias; 403 para morador e zelador.
        """
        self.entrar(self.ivonete)
        resp = self.client.get(reverse("relatorios"), {"inicio": "2026-10-01", "fim": "2026-10-31"})
        self.assertEqual(resp.context["total"], 5)
        self.assertContains(resp, "barras__barra")
        self.assertContains(resp, 'title="Hidráulica: 3 OS (60%)"')
        invertido = self.client.get(reverse("relatorios"), {"inicio": "2026-10-31", "fim": "2026-10-01"})
        self.assertContains(invertido, "A data final precisa ser igual ou posterior à inicial.")
        inicio, fim = invertido.context["inicio"], invertido.context["fim"]
        self.assertEqual(((fim - inicio).days, fim), (29, timezone.localdate()))
        self.assertEqual(self.client.get(reverse("relatorios")).context["fim"], timezone.localdate())
        for usuario in (self.ana, self.ze):
            self.entrar(usuario)
            self.assertEqual(self.client.get(reverse("relatorios")).status_code, 403)

    def test_exportacao_csv(self):
        """CT-R04 (RF18): a exportação gera um CSV para Excel com uma linha por OS do período.

        Passos: baixar o CSV de outubro como coordenação; tentar baixar como morador.
        Esperado: text/csv como anexo, BOM UTF-8, separador ";", cabeçalho e 5 linhas em ordem de abertura; a os1 com 24,0 h de atendimento; a OS de terceiro com o nome de quem relatou; 403 para o morador.
        """
        self.entrar(self.ivonete)
        resp = self.client.get(reverse("relatorios"), {"inicio": "2026-10-01", "fim": "2026-10-31", "formato": "csv"})
        self.assertTrue(resp["Content-Type"].startswith("text/csv"))
        self.assertIn('attachment; filename="zelah8_os_20261001_20261031.csv"', resp["Content-Disposition"])
        texto = resp.content.decode("utf-8")
        self.assertTrue(texto.startswith("﻿"))
        linhas = [linha.split(";") for linha in texto.lstrip("﻿").strip().splitlines()]
        self.assertEqual(linhas[0], RelatorioService.COLUNAS_CSV)
        self.assertEqual([linha[0] for linha in linhas[1:]],
                         [o.protocolo for o in (self.os1, self.os2, self.os3, self.os4, self.os6)])
        self.assertEqual((linhas[1][2], linhas[1][5], linhas[1][-1]), ("A-101", "Concluído", "24,0"))
        self.assertEqual((linhas[5][6], linhas[5][7]), ("Terceiro", "Maria (faxineira)"))
        self.entrar(self.ana)
        self.assertEqual(self.client.get(reverse("relatorios"), {"formato": "csv"}).status_code, 403)
