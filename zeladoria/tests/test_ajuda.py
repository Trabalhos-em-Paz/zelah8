"""
Testes das páginas de orientação (T24 — RNF02).

    docker compose exec web python manage.py test zeladoria.tests.test_ajuda -v 2
"""
from django.urls import reverse

from zeladoria.dominio import DESCRICAO_STATUS, StatusOS

from .base import CenarioTestCase


class PaginasDeOrientacaoTests(CenarioTestCase):
    def test_paginas_publicas_e_ligadas(self):
        """CT-L03 (RNF02, T24): as páginas de orientação abrem sem login e estão ligadas na tela de login e no menu de cada perfil.

        Passos: abrir /ajuda/, /ajuda/morador/ e /ajuda/equipe/ sem login; abrir a tela de login; entrar com cada perfil e abrir a página inicial.
        Esperado: 200 nas três páginas; o login tem "Como usar o ZelaH8"; o menu de morador, zelador e coordenação tem o link Ajuda.
        """
        for nome in ("ajuda", "ajuda_morador", "ajuda_equipe"):
            with self.subTest(pagina=nome):
                self.assertEqual(self.client.get(reverse(nome)).status_code, 200)
        self.assertContains(self.client.get(reverse("login")), "Como usar o ZelaH8")
        for usuario in (self.ana, self.ze, self.ivonete):
            with self.subTest(perfil=usuario.perfil):
                self.entrar(usuario)
                resp = self.client.get(reverse("inicio"), follow=True)
                self.assertContains(resp, f'href="{reverse("ajuda")}"')

    def test_conteudo_segue_o_dominio(self):
        """CT-L04 (RNF02, RF07, RF11): a orientação explica todos os status do ciclo com os mesmos nomes do sistema e o que a zeladoria não atende.

        Passos: abrir a ajuda do morador e a da equipe.
        Esperado: cada status de StatusOS aparece com a sua explicação nas duas páginas; a do morador cita ar-condicionado e geladeira; a da equipe explica o check sem rede e a falta de material.
        """
        morador = self.client.get(reverse("ajuda_morador"))
        equipe = self.client.get(reverse("ajuda_equipe"))
        for status in StatusOS:
            with self.subTest(status=status):
                for resp in (morador, equipe):
                    self.assertContains(resp, status.label)
                    self.assertContains(resp, DESCRICAO_STATUS[status])
        for texto in ("Ar-condicionado", "geladeira", "protocolo"):
            self.assertContains(morador, texto)
        for texto in ("Sem rede no alojamento", "Falta material", "Material chegou: retomar o serviço"):
            self.assertContains(equipe, texto)

    def test_morador_ve_o_significado_do_status(self):
        """CT-L05 (RNF02, RF02): no detalhe da OS, o morador lê o que o status atual quer dizer, com link para a explicação de todos.

        Passos: a Ana abre a sua OS recém-aberta.
        Esperado: a explicação de "Recebido" e o link "Entenda os status" para a ajuda do morador.
        """
        os_ = self.abrir_os_para(self.ana)
        self.entrar(self.ana)
        resp = self.client.get(reverse("detalhe_os", args=[os_.protocolo]))
        self.assertContains(resp, DESCRICAO_STATUS[StatusOS.RECEBIDO])
        self.assertContains(resp, f'{reverse("ajuda_morador")}#status')
