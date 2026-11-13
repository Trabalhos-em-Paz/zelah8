"""
Carga de dados de demonstração (T08, T15, T20 e T21).

Cria contas dos três perfis, materiais e OS em todos os status do ciclo,
para conhecer o sistema, demonstrar o fluxo à PO e testar o deploy:

    python manage.py carregar_demonstracao
    python manage.py carregar_demonstracao --senha "OutraSenha!2026"

As OS são criadas pelo próprio OrdemServicoService, então protocolo,
histórico e regras da máquina de estados são os mesmos do uso real.
Pode ser rodado de novo: contas e materiais existentes são reaproveitados e
as OS de demonstração só são criadas se ainda não existirem.

Segurança: as contas usam o domínio fictício @zelah8.demo e uma senha
conhecida. Por isso o comando se recusa a rodar com DJANGO_DEBUG=0 (produção)
sem --forcar, e nesse caso exige --senha.
"""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from zeladoria.models import Apartamento, Material, OrdemServico, Usuario
from zeladoria.servicos import MaterialService, OrdemServicoService

SENHA_PADRAO = "Demo!2026zelah8"
MARCA = "[demonstração]"  # identifica as OS criadas por este comando

CONTAS = [
    # e-mail, nome, perfil, apartamento
    ("coordenacao@zelah8.demo", "Ivonete (demonstração)", Usuario.COORDENACAO, None),
    ("ze@zelah8.demo", "José (zelador)", Usuario.ZELADOR, None),
    ("carlos@zelah8.demo", "Carlos (zelador)", Usuario.ZELADOR, None),
    ("ana@zelah8.demo", "Ana (A-101)", Usuario.MORADOR, ("A", "101")),
    ("bruno@zelah8.demo", "Bruno (B-202)", Usuario.MORADOR, ("B", "202")),
    ("carla@zelah8.demo", "Carla (E-105)", Usuario.MORADOR, ("E", "105")),
]

MATERIAIS = [
    ("Lâmpada LED 9 W", "un"),
    ("Resistência de chuveiro 220 V", "un"),
    ("Tomada 10 A", "un"),
    ("Fita veda-rosca", "rolo"),
    ("Silicone para vedação", "tubo"),
    ("Bucha e parafuso 6 mm", "un"),
]


class Command(BaseCommand):
    help = "Cria contas, materiais e OS de demonstração em todos os status do ciclo."

    def add_arguments(self, parser):
        parser.add_argument("--senha", help=f"Senha das contas de demonstração (padrão: {SENHA_PADRAO}).")
        parser.add_argument("--forcar", action="store_true", help="Permite rodar com DJANGO_DEBUG=0.")

    def handle(self, *args, **opcoes):
        senha = opcoes.get("senha")
        if not settings.DEBUG:
            if not opcoes["forcar"]:
                raise CommandError("Ambiente de produção (DEBUG=0): use --forcar e --senha se for mesmo um ambiente de teste.")
            if not senha:
                raise CommandError("Com --forcar, informe uma senha própria com --senha.")
        senha = senha or SENHA_PADRAO
        if len(senha) < 8:
            raise CommandError("Use uma senha com pelo menos 8 caracteres.")

        with transaction.atomic():
            contas = self._contas(senha)
            self._materiais()
            criadas = self._ordens(contas)

        self.stdout.write(self.style.SUCCESS("Dados de demonstração prontos."))
        self.stdout.write(f"OS de demonstração criadas agora: {criadas}")
        self.stdout.write(f"Senha de todas as contas: {senha}")
        for email, nome, perfil, _ in CONTAS:
            self.stdout.write(f"  {Usuario(perfil=perfil).get_perfil_display():<12} {email:<26} {nome}")

    # ------------------------------------------------------------------
    def _contas(self, senha):
        contas = {}
        for email, nome, perfil, ap in CONTAS:
            apartamento = Apartamento.objects.get(bloco=ap[0], numero=ap[1]) if ap else None
            usuario = Usuario.objects.filter(email=email).first()
            if usuario is None:
                usuario = Usuario.objects.create_user(email, senha, nome=nome, perfil=perfil, apartamento=apartamento)
            contas[email.split("@")[0]] = usuario
        return contas

    def _materiais(self):
        for nome, unidade in MATERIAIS:
            Material.objects.get_or_create(nome=nome, defaults={"unidade_medida": unidade})

    def _ordens(self, c):
        """Uma OS por etapa do ciclo (Figura 3 do Lab 03), na ordem em que costumam acontecer."""
        if OrdemServico.objects.filter(descricao__startswith=MARCA).exists():
            return 0
        S = OrdemServicoService
        coord, ze, carlos = c["coordenacao"], c["ze"], c["carlos"]

        def abrir(morador, categoria, descricao, disponibilidade="Seg a sex, depois das 18h"):
            return S.abrir_os({
                "categoria": categoria,
                "descricao": f"{MARCA} {descricao}",
                "disponibilidade": disponibilidade,
            }, morador)

        # RECEBIDO: acabou de chegar à coordenação.
        abrir(c["ana"], "HIDRAULICA", "A pia do banheiro está vazando por baixo do gabinete.")

        # AGUARDANDO_ANALISE: categorizada, ainda sem zelador.
        os_ = abrir(c["bruno"], "ELETRICA", "O chuveiro queimou e não esquenta mais.", "Qualquer horário")
        S.categorizar(os_, "ELETRICA", coord)

        # EM_ANDAMENTO: atribuída ao José.
        os_ = abrir(c["carla"], "ESTRUTURAL", "Infiltração no teto do quarto depois da chuva.", "Fins de semana")
        S.categorizar(os_, "ESTRUTURAL", coord)
        S.atribuir(os_, ze, coord)

        # EM_ANDAMENTO e depois AGUARDANDO_MATERIAL: o José avisa que falta a tomada (RF16).
        os_ = abrir(c["ana"], "ELETRICA", "A tomada ao lado da cama parou de funcionar.")
        S.categorizar(os_, "ELETRICA", coord)
        S.atribuir(os_, ze, coord)
        MaterialService.sinalizar_falta(
            os_, Material.objects.get(nome="Tomada 10 A"), ze, "A tomada derreteu; precisa trocar a peça inteira.")

        # CONCLUIDO: o Carlos registrou o material (RF15), comentou (RF10) e deu o check (RF09).
        os_ = abrir(c["bruno"], "INSTALACAO", "Instalar uma prateleira na parede da sala.", "Ter e qui, de manhã")
        S.categorizar(os_, "INSTALACAO", coord)
        S.atribuir(os_, carlos, coord)
        MaterialService.registrar_consumo(os_, Material.objects.get(nome="Bucha e parafuso 6 mm"), 4, carlos)
        S.adicionar_observacao(os_, "Prateleira instalada e nivelada.", carlos)
        S.concluir(os_, carlos)

        # RECUSADO: serviço que a zeladoria não presta (RF11).
        os_ = abrir(c["carla"], "OUTROS", "O ar-condicionado do quarto não liga.")
        S.recusar(
            os_,
            "Ar-condicionado não é atendido pela zeladoria do H8.",
            "Procure a empresa de manutenção de ar-condicionado indicada pela administração do H8.",
            coord,
        )
        return OrdemServico.objects.filter(descricao__startswith=MARCA).count()
