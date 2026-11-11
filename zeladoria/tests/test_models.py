"""
Testes de unidade dos modelos (T03 - DER) do ZelaH8.

Executar com:
    docker compose exec web python manage.py test zeladoria.tests.test_models -v 2

Cada classe corresponde a um grupo de casos do Plano de Testes (Lab 05).
Os IDs CT-Mxx no docstring de cada teste fazem a rastreabilidade
caso de teste <-> requisito/restrição do DER.
"""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from zeladoria.models import (
    AlertaFaltaMaterial,
    Apartamento,
    ConsumoMaterial,
    HistoricoStatus,
    Material,
    Observacao,
    OrdemServico,
    Usuario,
)


class BaseModelTestCase(TestCase):
    """Cria um conjunto mínimo de dados reutilizado pelos testes."""

    @classmethod
    def setUpTestData(cls):
        cls.ap = Apartamento.objects.get(bloco="A", numero="101")  # carregado pela migração 0004
        cls.morador = Usuario.objects.create(
            nome="Morador Teste",
            email="morador@h8.ita.br",
            password="x",
            perfil="MORADOR",
            apartamento=cls.ap,
        )
        cls.zelador = Usuario.objects.create(
            nome="Zelador Teste",
            email="zelador@h8.ita.br",
            password="x",
            perfil="ZELADOR",
        )
        cls.coord = Usuario.objects.create(
            nome="Coordenação Teste",
            email="coord@h8.ita.br",
            password="x",
            perfil="COORDENACAO",
        )
        cls.material = Material.objects.create(nome="Lâmpada LED", unidade_medida="un")

    def nova_os(self, protocolo="ZH8-0001", **extra):
        dados = dict(
            protocolo=protocolo,
            apartamento=self.ap,
            solicitante=self.morador,
            origem="MORADOR",
            categoria="ELETRICA",
            prioridade="MEDIA",
            status="RECEBIDO",
            descricao="Lâmpada do quarto queimada",
            disponibilidade="Seg a sex, após 18h",
        )
        dados.update(extra)
        return OrdemServico.objects.create(**dados)


# ---------------------------------------------------------------------------
# Apartamento
# ---------------------------------------------------------------------------
class ApartamentoTests(BaseModelTestCase):
    def test_bloco_numero_unicos(self):
        """CT-M01: não pode existir dois apartamentos com o mesmo (bloco, número)."""
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Apartamento.objects.create(bloco="A", numero="101")

    def test_mesmo_numero_em_blocos_diferentes(self):
        """CT-M02: o mesmo número em blocos diferentes é permitido."""
        # Na carga do H8, o 101 existe nos blocos A, D, E, F, G, H e I.
        blocos = sorted(Apartamento.objects.filter(numero="101").values_list("bloco", flat=True))
        self.assertEqual(blocos, list("ADEFGHI"))

    def test_restricao_financeira_padrao_falsa(self):
        """CT-M03: apartamento novo nasce sem restrição financeira."""
        self.assertFalse(self.ap.restricao_financeira)

    def test_carga_dos_apartamentos_do_h8(self):
        """CT-A19 (T20): a migração 0004 cadastra os 233 apartamentos do H8, nas faixas de cada bloco."""
        esperado = {"A": 42, "B": 41, "C": 30, "D": 16, "E": 16, "F": 24, "G": 24, "H": 20, "I": 20}
        for bloco, total in esperado.items():
            with self.subTest(bloco=bloco):
                self.assertEqual(Apartamento.objects.filter(bloco=bloco).count(), total)
        self.assertEqual(Apartamento.objects.count(), 233)
        for bloco, numero in (("A", "142"), ("B", "241"), ("C", "330"), ("F", "308"), ("I", "210")):
            self.assertTrue(Apartamento.objects.filter(bloco=bloco, numero=numero).exists())
        for bloco, numero in (("A", "143"), ("B", "200"), ("D", "301"), ("H", "111")):
            self.assertFalse(Apartamento.objects.filter(bloco=bloco, numero=numero).exists())

    def test_bloco_e_numero_validados(self):
        """CT-M26: bloco fora de A a I ou número não numérico são recusados na validação."""
        for bloco, numero in (("J", "101"), ("A", "10a"), ("A", "12345")):
            with self.subTest(bloco=bloco, numero=numero):
                with self.assertRaises(ValidationError):
                    Apartamento(bloco=bloco, numero=numero).full_clean()
        Apartamento(bloco="I", numero="9").full_clean()

    def test_str(self):
        """CT-M04: representação textual 'bloco-numero'."""
        self.assertEqual(str(self.ap), "A-101")

    def test_apartamento_com_os_nao_pode_ser_excluido(self):
        """CT-M05: apartamento com OS vinculada é protegido (PROTECT)."""
        self.nova_os()
        with self.assertRaises(ProtectedError):
            self.ap.delete()


# ---------------------------------------------------------------------------
# Usuário
# ---------------------------------------------------------------------------
class UsuarioTests(BaseModelTestCase):
    def test_email_unico(self):
        """CT-M06: e-mail é único entre usuários."""
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Usuario.objects.create(
                    nome="Outro", email="morador@h8.ita.br", password="x", perfil="MORADOR"
                )

    def test_perfil_invalido_rejeitado_na_validacao(self):
        """CT-M07: perfil fora do domínio é rejeitado pela validação do modelo."""
        u = Usuario(nome="X", email="x@h8.ita.br", password="x", perfil="ADMIN")
        with self.assertRaises(ValidationError):
            u.full_clean()

    def test_zelador_e_coordenacao_sem_apartamento(self):
        """CT-M08: zelador e coordenação não precisam de apartamento."""
        self.zelador.full_clean()
        self.coord.full_clean()
        self.assertIsNone(self.zelador.apartamento)

    def test_usuario_ativo_por_padrao(self):
        """CT-M09: usuário novo nasce ativo."""
        self.assertTrue(self.morador.ativo)


# ---------------------------------------------------------------------------
# Ordem de Serviço
# ---------------------------------------------------------------------------
class OrdemServicoTests(BaseModelTestCase):
    def test_criacao_valida(self):
        """CT-M10: OS com todos os campos obrigatórios é criada e validada."""
        os_ = self.nova_os()
        os_.full_clean()
        self.assertIsNotNone(os_.aberta_em)
        self.assertIsNone(os_.concluida_em)
        self.assertIsNone(os_.zelador)

    def test_protocolo_unico(self):
        """CT-M11: protocolo é único (RF02)."""
        self.nova_os("ZH8-0001")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.nova_os("ZH8-0001")

    def test_os_aberta_por_terceiro(self):
        """CT-M12: OS pode ser aberta sem solicitante (terceiro / presencial)."""
        os_ = self.nova_os(solicitante=None, origem="TERCEIRO", nome_terceiro="Visitante")
        os_.full_clean()
        self.assertIsNone(os_.solicitante)

    def test_descricao_obrigatoria(self):
        """CT-M13: descrição vazia é rejeitada na validação (RF01)."""
        os_ = OrdemServico(
            protocolo="ZH8-0002", apartamento=self.ap, origem="MORADOR",
            categoria="ELETRICA", prioridade="MEDIA", status="RECEBIDO",
            descricao="", disponibilidade="manhã", solicitante=self.morador,
        )
        with self.assertRaises(ValidationError) as erro:
            os_.full_clean()
        self.assertIn("descricao", erro.exception.message_dict)

    def test_enumeracoes_invalidas_rejeitadas_na_validacao(self):
        """CT-M14: status, categoria, prioridade e origem fora do domínio são rejeitados."""
        campos_invalidos = {
            "status": "INEXISTENTE",
            "categoria": "JARDINAGEM",
            "prioridade": "ALTISSIMA",
            "origem": "EMAIL",
        }
        for campo, valor in campos_invalidos.items():
            with self.subTest(campo=campo):
                os_ = OrdemServico(
                    protocolo=f"ZH8-{campo}"[:20], apartamento=self.ap, origem="MORADOR",
                    categoria="ELETRICA", prioridade="MEDIA", status="RECEBIDO",
                    descricao="d", disponibilidade="manhã", solicitante=self.morador,
                )
                setattr(os_, campo, valor)
                with self.assertRaises(ValidationError) as erro:
                    os_.full_clean()
                self.assertIn(campo, erro.exception.message_dict)

    def test_excluir_zelador_mantem_os(self):
        """CT-M15: excluir o zelador não apaga a OS (SET_NULL)."""
        z = Usuario.objects.create(nome="Z2", email="z2@h8.ita.br", password="x", perfil="ZELADOR")
        os_ = self.nova_os(zelador=z)
        z.delete()
        os_.refresh_from_db()
        self.assertIsNone(os_.zelador)

    def test_str(self):
        """CT-M16: representação textual inclui protocolo e status legível."""
        self.assertEqual(str(self.nova_os()), "OS ZH8-0001 - Recebido")


# ---------------------------------------------------------------------------
# Composições: histórico, observação, consumo, alerta
# ---------------------------------------------------------------------------
class ComposicaoTests(BaseModelTestCase):
    def test_excluir_os_apaga_historico_e_observacoes(self):
        """CT-M17: histórico e observações são excluídos em cascata com a OS."""
        os_ = self.nova_os()
        HistoricoStatus.objects.create(
            ordem_servico=os_, alterado_por=self.coord,
            status_anterior=None, status_novo="RECEBIDO",
        )
        Observacao.objects.create(ordem_servico=os_, autor=self.coord, texto="ok")
        os_.delete()
        self.assertEqual(HistoricoStatus.objects.count(), 0)
        self.assertEqual(Observacao.objects.count(), 0)

    def test_historico_status_anterior_nulo_na_criacao(self):
        """CT-M18: primeiro registro de histórico aceita status_anterior nulo."""
        os_ = self.nova_os()
        h = HistoricoStatus.objects.create(
            ordem_servico=os_, alterado_por=self.morador, status_novo="RECEBIDO"
        )
        self.assertIsNone(h.status_anterior)
        self.assertIsNotNone(h.alterado_em)
        self.assertEqual(os_.historicos.count(), 1)

    def test_autor_de_historico_nao_pode_ser_excluido(self):
        """CT-M19: usuário que alterou status é protegido (auditoria, RF07)."""
        os_ = self.nova_os()
        HistoricoStatus.objects.create(
            ordem_servico=os_, alterado_por=self.coord, status_novo="RECEBIDO"
        )
        with self.assertRaises(ProtectedError):
            self.coord.delete()

    def test_consumo_material_par_unico(self):
        """CT-M20: não pode haver dois consumos do mesmo material na mesma OS."""
        os_ = self.nova_os()
        ConsumoMaterial.objects.create(
            ordem_servico=os_, material=self.material,
            registrado_por=self.zelador, quantidade=Decimal("2.00"),
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ConsumoMaterial.objects.create(
                    ordem_servico=os_, material=self.material,
                    registrado_por=self.zelador, quantidade=Decimal("1.00"),
                )

    def test_material_nome_unico(self):
        """CT-M21: nome de material é único."""
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Material.objects.create(nome="Lâmpada LED", unidade_medida="un")

    def test_material_consumido_nao_pode_ser_excluido(self):
        """CT-M22: material com consumo registrado é protegido."""
        os_ = self.nova_os()
        ConsumoMaterial.objects.create(
            ordem_servico=os_, material=self.material,
            registrado_por=self.zelador, quantidade=Decimal("1.00"),
        )
        with self.assertRaises(ProtectedError):
            self.material.delete()

    def test_alerta_falta_material_nasce_aberto(self):
        """CT-M23: alerta de falta nasce não resolvido e some com a OS."""
        os_ = self.nova_os()
        alerta = AlertaFaltaMaterial.objects.create(
            material=self.material, ordem_servico=os_, sinalizado_por=self.zelador
        )
        self.assertIsNone(alerta.resolvido_em)
        os_.delete()
        self.assertEqual(AlertaFaltaMaterial.objects.count(), 0)


# ---------------------------------------------------------------------------
# Restrições CHECK do DER no nível do banco
# ---------------------------------------------------------------------------
class RestricoesBancoTests(BaseModelTestCase):
    """
    O DER (Lab 03) exige CHECK no banco para as enumerações. Os `choices` do
    Django só validam em full_clean()/formulários; um .save() direto gravava
    qualquer valor (DEF-01, encontrado na linha de base do Lab 05).

    Corrigido com models.CheckConstraint no Meta de Usuario, OrdemServico e
    HistoricoStatus (migração 0008). O @unittest.expectedFailure foi
    removido: CT-M24 e CT-M25 agora são exigidos como os demais casos.
    """

    def test_banco_rejeita_status_invalido(self):
        """CT-M24 (DEF-01): o banco rejeita status fora do domínio."""
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.nova_os(status="QUALQUER_COISA")

    def test_banco_rejeita_perfil_invalido(self):
        """CT-M25 (DEF-01): o banco rejeita perfil fora do domínio."""
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Usuario.objects.create(
                    nome="X", email="y@h8.ita.br", password="x", perfil="ADMIN"
                )

    def test_banco_rejeita_categoria_prioridade_origem_e_historico_invalidos(self):
        """CT-M28 (DEF-01): o banco rejeita categoria, prioridade, origem e status de histórico fora do domínio.

        Passos: gravar com save() direto (sem full_clean) uma OS com cada campo inválido e um histórico com status inválido.
        Esperado: o PostgreSQL recusa cada gravação com IntegrityError; os valores antigos do DEF-02 (ALVENARIA, URGENTE, WEB) também são recusados.
        """
        invalidos = {
            "categoria": ["JARDINAGEM", "ALVENARIA"],
            "prioridade": ["ALTISSIMA", "URGENTE"],
            "origem": ["EMAIL", "WEB"],
        }
        for campo, valores in invalidos.items():
            for valor in valores:
                with self.subTest(campo=campo, valor=valor):
                    with self.assertRaises(IntegrityError):
                        with transaction.atomic():
                            self.nova_os(protocolo=f"ZH8-{valor}"[:20], **{campo: valor})
        os_ = self.nova_os()
        for anterior, novo in ((None, "QUALQUER"), ("QUALQUER", "RECEBIDO")):
            with self.subTest(status_anterior=anterior, status_novo=novo):
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        HistoricoStatus.objects.create(
                            ordem_servico=os_, alterado_por=self.coord,
                            status_anterior=anterior, status_novo=novo,
                        )
