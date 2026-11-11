"""
Camada de aplicação (regras de negócio) — classes de projeto da Figura 4
do Relatório Descritivo (Lab 03).

Regra de arquitetura: views, Admin e comandos NÃO alteram o status de uma OS
diretamente. Toda mudança passa por ``OrdemServicoService``, que valida a
transição na ``MaquinaEstadosOS``, confere a permissão do autor na
``PoliticaAcesso`` e grava o ``HistoricoStatus`` — em um único lugar, seja a
requisição originada da tela do morador, da coordenação ou do zelador.
"""
import secrets
from decimal import Decimal, InvalidOperation
import unicodedata
import uuid

from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Count, F, Q, Sum
from django.utils import timezone

from .dominio import Categoria, Origem, Perfil, Prioridade, StatusOS
from .excecoes import AcaoNaoPermitida, DadosInvalidos, TransicaoInvalida
from .maquina_estados import MaquinaEstadosOS
from .models import (
    AlertaFaltaMaterial,
    ConsumoMaterial,
    EnvioIdempotente,
    HistoricoStatus,
    Material,
    Observacao,
    OrdemServico,
    Usuario,
)


class GeradorProtocolo:
    """
    Gera o protocolo da OS (RF02).

    O protocolo não é sequencial: usa 6 caracteres aleatórios de um
    alfabeto sem símbolos ambíguos (sem 0/O, 1/I/L), o que impede inferir
    o protocolo de outras OS (recomendação do DER e RNF05).
    Formato: H8-XXXXXX (9 caracteres, cabe no varchar(20) do DER).
    """

    PREFIXO = "H8-"
    ALFABETO = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
    TAMANHO = 6
    TENTATIVAS = 10

    @classmethod
    def gerar(cls):
        for _ in range(cls.TENTATIVAS):
            sufixo = "".join(secrets.choice(cls.ALFABETO) for _ in range(cls.TAMANHO))
            protocolo = cls.PREFIXO + sufixo
            if not OrdemServico.objects.filter(protocolo=protocolo).exists():
                return protocolo
        raise RuntimeError("Não foi possível gerar um protocolo único.")


class PoliticaAcesso:
    """
    Política de visibilidade e de alteração das OS (RF08, RNF05).

    O filtro é aplicado na consulta ao banco, e não apenas na interface:
    - morador: somente as OS que ele abriu;
    - zelador: somente as OS atribuídas a ele;
    - coordenação: todas.
    """

    @staticmethod
    def os_visiveis_para(usuario):
        consulta = OrdemServico.objects.select_related("apartamento", "zelador", "solicitante")
        if not getattr(usuario, "is_authenticated", False) or not usuario.is_active:
            return consulta.none()
        if usuario.perfil == Usuario.COORDENACAO:
            return consulta
        if usuario.perfil == Usuario.ZELADOR:
            return consulta.filter(zelador=usuario)
        if usuario.perfil == Usuario.MORADOR:
            return consulta.filter(solicitante=usuario)
        return consulta.none()

    @classmethod
    def pode_ver(cls, usuario, os_):
        return cls.os_visiveis_para(usuario).filter(pk=os_.pk).exists()

    @staticmethod
    def pode_alterar(usuario, os_):
        """
        Quem pode executar ações de atendimento na OS (podeAlterar da Figura 4):
        a coordenação, em qualquer OS; o zelador, só nas atribuídas a ele.
        O morador apenas acompanha. Conta desativada não altera nada.
        """
        if not getattr(usuario, "is_authenticated", False) or not usuario.is_active:
            return False
        if usuario.perfil == Usuario.COORDENACAO:
            return True
        if usuario.perfil == Usuario.ZELADOR:
            return os_.zelador_id == usuario.pk
        return False


class SugestorPrioridade:
    """
    Sugere a prioridade de uma OS pela regra de negócio do Documento de
    Requisitos (Lab 02, seção 2.4) — RF06:

    - demandas hidráulicas e elétricas urgentes (cano estourado, esgoto
      vazando, chuveiro queimado...) têm prioridade IMEDIATA;
    - instalações de menor complexidade (mudança de móvel, prateleira,
      cabide...) têm prioridade BAIXA;
    - o restante fica MÉDIA.

    É só uma sugestão aplicada na abertura, para que uma emergência apareça
    no topo do painel na hora; a coordenação confirma ou muda a prioridade
    (OrdemServicoService.priorizar). As palavras são comparadas sem acentos
    e sem diferenciar maiúsculas.
    """

    URGENTES = (
        "estour", "esgoto", "alag", "inund", "jorr", "curto", "faisca", "fumaca",
        "choque", "queimad", "cheiro de queimado", "sem energia", "sem luz", "sem agua",
    )
    BAIXA_COMPLEXIDADE = (
        "prateleira", "cabide", "movel", "moveis", "quadro", "suporte", "cortina", "varal", "gancho",
    )

    @staticmethod
    def normalizar(texto):
        """Minúsculas e sem acentos: "Faísca" -> "faisca"."""
        decomposto = unicodedata.normalize("NFKD", (texto or "").lower())
        return "".join(c for c in decomposto if not unicodedata.combining(c))

    @classmethod
    def sugerir(cls, categoria, descricao):
        texto = cls.normalizar(descricao)
        if categoria in (Categoria.HIDRAULICA, Categoria.ELETRICA) and any(p in texto for p in cls.URGENTES):
            return Prioridade.IMEDIATA
        if categoria == Categoria.INSTALACAO and any(p in texto for p in cls.BAIXA_COMPLEXIDADE):
            return Prioridade.BAIXA
        return Prioridade.MEDIA


class OrdemServicoService:
    """Operações sobre a OS que envolvem mais de uma regra de negócio."""

    STATUS_INICIAL = StatusOS.RECEBIDO
    # OS aberta pelo próprio morador no site (RF12 trata a aberta por terceiro).
    ORIGEM_MORADOR = Origem.MORADOR
    # A prioridade nasce da regra de negócio (SugestorPrioridade, RF06) e a
    # coordenação confirma ou muda depois. MÉDIA quando a regra não se aplica.
    PRIORIDADE_PADRAO = Prioridade.MEDIA

    # ------------------------------------------------------------------
    # Abertura (RF01, RF02)
    # ------------------------------------------------------------------
    @classmethod
    def abrir_os(cls, dados, solicitante):
        """
        Abre uma OS em nome do morador (RF01): gera o protocolo (RF02),
        grava o status inicial e o primeiro registro do histórico (RF07).
        """
        if solicitante.apartamento_id is None:
            raise ValueError("O morador precisa estar vinculado a um apartamento.")
        with transaction.atomic():
            os_ = OrdemServico.objects.create(
                protocolo=GeradorProtocolo.gerar(),
                apartamento=solicitante.apartamento,
                solicitante=solicitante,
                origem=cls.ORIGEM_MORADOR,
                categoria=dados["categoria"],
                prioridade=SugestorPrioridade.sugerir(dados["categoria"], dados["descricao"]),
                status=cls.STATUS_INICIAL,
                descricao=dados["descricao"],
                disponibilidade=dados["disponibilidade"],
            )
            HistoricoStatus.objects.create(
                ordem_servico=os_,
                alterado_por=solicitante,
                status_anterior=None,
                status_novo=cls.STATUS_INICIAL,
            )
        return os_

    @classmethod
    def abrir_os_terceiro(cls, dados, apartamento, nome_terceiro, autor):
        """
        Registra uma OS relatada por terceiro (RF12), como a faxineira, que não
        tem conta no sistema: a coordenação lança a OS com origem TERCEIRO e o
        nome de quem relatou. O solicitante fica vazio (multiplicidade 0..1 do
        DER), então a OS não aparece em "Minhas OS" de nenhum morador (RNF05).
        """
        cls._exigir_coordenacao(autor, "registrar OS de terceiros")
        nome_terceiro = (nome_terceiro or "").strip()
        if not nome_terceiro:
            raise DadosInvalidos("Informe quem relatou o problema (ex.: Maria, faxineira).")
        prioridade = dados.get("prioridade") or SugestorPrioridade.sugerir(dados["categoria"], dados["descricao"])
        with transaction.atomic():
            os_ = OrdemServico.objects.create(
                protocolo=GeradorProtocolo.gerar(),
                apartamento=apartamento,
                solicitante=None,
                origem=Origem.TERCEIRO,
                nome_terceiro=nome_terceiro[:120],
                categoria=dados["categoria"],
                prioridade=prioridade,
                status=cls.STATUS_INICIAL,
                descricao=dados["descricao"],
                disponibilidade=dados["disponibilidade"],
            )
            HistoricoStatus.objects.create(
                ordem_servico=os_, alterado_por=autor, status_anterior=None, status_novo=cls.STATUS_INICIAL,
            )
        return os_

    # ------------------------------------------------------------------
    # Ciclo de status (RF07, T13)
    # ------------------------------------------------------------------
    @staticmethod
    def _travar(os_):
        """
        Relê a OS com SELECT ... FOR UPDATE dentro da transação corrente.

        Dois pedidos simultâneos para a mesma OS (por exemplo, dois toques no
        "check") ficam em fila: o segundo já enxerga o status gravado pelo
        primeiro e é recusado pela máquina de estados, em vez de duplicar o
        histórico.
        """
        return OrdemServico.objects.select_for_update().get(pk=os_.pk)

    @staticmethod
    def _nome(status):
        return StatusOS(status).label if status in StatusOS.values else status

    @classmethod
    def _transicionar(cls, os_, novo, autor):
        """
        Aplica ``os_.status -> novo`` em uma OS já travada e grava o histórico.

        Valida, nesta ordem: (1) a seta existe na Figura 3; (2) o perfil do autor
        pode executá-la; (3) o autor pode agir nesta OS (zelador só nas suas);
        (4) pré-condições do destino (zelador definido, motivo da recusa).
        Qualquer falha levanta erro e nada é gravado.
        """
        atual = os_.status
        if not MaquinaEstadosOS.permitida(atual, novo):
            if MaquinaEstadosOS.eh_final(atual):
                raise TransicaoInvalida(
                    f"A OS {os_.protocolo} está com status “{cls._nome(atual)}” e não pode mais mudar de status."
                )
            raise TransicaoInvalida(
                f"Não é possível passar a OS de “{cls._nome(atual)}” para “{cls._nome(novo)}”."
            )
        if not MaquinaEstadosOS.perfil_autorizado(atual, novo, autor.perfil):
            raise AcaoNaoPermitida("Seu perfil não pode fazer esta mudança de status.")
        if not PoliticaAcesso.pode_alterar(autor, os_):
            raise AcaoNaoPermitida("Esta OS não está atribuída a você.")
        if novo == StatusOS.EM_ANDAMENTO and os_.zelador_id is None:
            raise TransicaoInvalida("Atribua a OS a um zelador antes de iniciar o atendimento.")
        if novo == StatusOS.RECUSADO and not (
            (os_.motivo_recusa or "").strip() and (os_.orientacao or "").strip()
        ):
            raise DadosInvalidos("Para recusar, informe o motivo e a orientação ao morador.")

        campos = ["status"]
        os_.status = novo
        if novo == StatusOS.CONCLUIDO:
            os_.concluida_em = timezone.now()  # CT-E05
            campos.append("concluida_em")
        if novo == StatusOS.RECUSADO:
            campos += ["motivo_recusa", "orientacao"]
        os_.save(update_fields=campos)
        HistoricoStatus.objects.create(
            ordem_servico=os_, alterado_por=autor, status_anterior=atual, status_novo=novo,
        )
        return os_

    @classmethod
    def alterar_status(cls, os_, novo, autor):
        """
        Muda o status da OS respeitando a Figura 3 (alterarStatus da Figura 4).

        Para recusar use ``recusar`` (exige motivo e orientação, RF11); para
        atribuir use ``atribuir`` (exige o zelador, RF04).
        Devolve a OS atualizada; a instância recebida também é recarregada.
        """
        with transaction.atomic():
            travada = cls._travar(os_)
            cls._transicionar(travada, novo, autor)
        os_.refresh_from_db()
        return os_

    @classmethod
    def concluir(cls, os_, autor):
        """O "check" de conclusão do zelador (RF09): EM_ANDAMENTO -> CONCLUIDO."""
        return cls.alterar_status(os_, StatusOS.CONCLUIDO, autor)

    # ------------------------------------------------------------------
    # Ações da coordenação (T12 — RF04, RF05)
    # ------------------------------------------------------------------
    @staticmethod
    def _exigir_coordenacao(autor, acao):
        if not (getattr(autor, "is_active", False) and autor.perfil == Perfil.COORDENACAO):
            raise AcaoNaoPermitida(f"Só a coordenação pode {acao}.")

    @staticmethod
    def _exigir_aberta(os_):
        if MaquinaEstadosOS.eh_final(os_.status):
            raise TransicaoInvalida(
                f"A OS {os_.protocolo} está com status “{StatusOS(os_.status).label}” e não pode mais ser alterada."
            )

    @classmethod
    def categorizar(cls, os_, categoria, autor):
        """
        A coordenação confirma ou corrige a categoria informada pelo morador
        (RF05). Uma OS RECEBIDO passa a AGUARDANDO_ANALISE; nos demais status
        abertos só a categoria muda (correção depois da visita, por exemplo).
        """
        cls._exigir_coordenacao(autor, "categorizar a OS")
        if categoria not in Categoria.values:
            raise DadosInvalidos("Escolha uma das categorias da zeladoria.")
        with transaction.atomic():
            travada = cls._travar(os_)
            cls._exigir_aberta(travada)
            if travada.categoria != categoria:
                travada.categoria = categoria
                travada.save(update_fields=["categoria"])
            if travada.status == StatusOS.RECEBIDO:
                cls._transicionar(travada, StatusOS.AGUARDANDO_ANALISE, autor)
        os_.refresh_from_db()
        return os_

    @classmethod
    def atribuir(cls, os_, zelador, autor):
        """
        Atribui a OS a um zelador ativo (RF04). Em AGUARDANDO_ANALISE o
        atendimento começa (EM_ANDAMENTO, Figura 3); em EM_ANDAMENTO ou
        AGUARDANDO_MATERIAL é uma reatribuição e o status não muda.
        A OS precisa ter sido categorizada antes (RECEBIDO é recusado).
        """
        cls._exigir_coordenacao(autor, "atribuir a OS")
        if zelador is None or zelador.perfil != Perfil.ZELADOR or not zelador.is_active:
            raise DadosInvalidos("Escolha um zelador ativo para a OS.")
        with transaction.atomic():
            travada = cls._travar(os_)
            cls._exigir_aberta(travada)
            if travada.status == StatusOS.RECEBIDO:
                raise TransicaoInvalida("Categorize a OS antes de atribuí-la a um zelador.")
            travada.zelador = zelador
            travada.save(update_fields=["zelador"])
            if travada.status == StatusOS.AGUARDANDO_ANALISE:
                cls._transicionar(travada, StatusOS.EM_ANDAMENTO, autor)
        os_.refresh_from_db()
        return os_

    # ------------------------------------------------------------------
    # Observações (RF10 — incremento 2)
    # ------------------------------------------------------------------
    TAMANHO_MAXIMO_OBSERVACAO = 1000

    @classmethod
    def adicionar_observacao(cls, os_, texto, autor):
        """
        Registra uma observação na OS (RF10), em qualquer status. Pode quem
        enxerga a OS pela PoliticaAcesso: o morador que a abriu, o zelador
        atribuído e a coordenação. A observação fica visível para os três.
        """
        texto = (texto or "").strip()
        if not texto:
            raise DadosInvalidos("Escreva a observação antes de enviar.")
        if len(texto) > cls.TAMANHO_MAXIMO_OBSERVACAO:
            raise DadosInvalidos(f"A observação pode ter até {cls.TAMANHO_MAXIMO_OBSERVACAO} caracteres.")
        if not PoliticaAcesso.pode_ver(autor, os_):
            raise AcaoNaoPermitida("Você não tem acesso a esta OS.")
        return Observacao.objects.create(ordem_servico=os_, autor=autor, texto=texto)

    # ------------------------------------------------------------------
    # Priorização (RF06 — incremento 2)
    # ------------------------------------------------------------------
    @classmethod
    def priorizar(cls, os_, prioridade, autor):
        """
        A coordenação define a prioridade conforme urgência e tipo (RF06).
        Vale para qualquer OS ainda aberta e não muda o status.
        """
        cls._exigir_coordenacao(autor, "priorizar a OS")
        if prioridade not in Prioridade.values:
            raise DadosInvalidos("Escolha uma das prioridades: imediata, alta, média ou baixa.")
        with transaction.atomic():
            travada = cls._travar(os_)
            cls._exigir_aberta(travada)
            if travada.prioridade != prioridade:
                travada.prioridade = prioridade
                travada.save(update_fields=["prioridade"])
        os_.refresh_from_db()
        return os_

    @classmethod
    def recusar(cls, os_, motivo, orientacao, autor):
        """
        Recusa/encerra a OS de serviço não atendido pela zeladoria (RF11), com
        a orientação ao morador e a possível indicação de técnico externo.
        """
        motivo = (motivo or "").strip()
        orientacao = (orientacao or "").strip()
        if not motivo or not orientacao:
            raise DadosInvalidos("Para recusar, informe o motivo e a orientação ao morador.")
        with transaction.atomic():
            travada = cls._travar(os_)
            travada.motivo_recusa = motivo
            travada.orientacao = orientacao
            cls._transicionar(travada, StatusOS.RECUSADO, autor)
        os_.refresh_from_db()
        return os_


class ExecucaoIdempotente:
    """
    Executa uma ação sobre a OS uma única vez por chave de envio (RNF03, T17).

    O celular do zelador gera uma chave (UUID) para cada ação e a reenvia até
    receber resposta. Fluxo, tudo na mesma transação:

    1. grava a chave em ``envio_idempotente`` (UNIQUE no banco);
    2. se a chave já existia, a ação não é aplicada de novo: devolve
       ``repetido=True`` e a fila trata o envio como bem-sucedido;
    3. se a ação falhar por regra de negócio, a transação inteira é desfeita,
       inclusive a chave, e o erro sobe para a view.

    Dois reenvios simultâneos com a mesma chave também são seguros: o segundo
    INSERT espera o primeiro terminar e cai no caso 2.
    """

    @staticmethod
    def validar_chave(chave):
        """Converte o texto recebido em UUID; texto inválido é erro do cliente."""
        try:
            return uuid.UUID(str(chave))
        except (TypeError, ValueError, AttributeError):
            raise DadosInvalidos("Chave de envio inválida. Recarregue a página e tente de novo.")

    @classmethod
    def executar(cls, chave, usuario, os_, acao, funcao):
        """
        Roda ``funcao()`` e devolve ``(resultado, repetido)``. Sem chave (envio
        por um navegador sem JavaScript, por exemplo), apenas executa.
        """
        if not chave:
            return funcao(), False
        chave = cls.validar_chave(chave)
        with transaction.atomic():
            try:
                with transaction.atomic():  # ponto de salvamento: a falha não aborta a transação externa
                    EnvioIdempotente.objects.create(
                        chave=chave, usuario=usuario, ordem_servico=os_, acao=acao,
                    )
            except IntegrityError:
                anterior = EnvioIdempotente.objects.get(chave=chave)
                if (anterior.usuario_id, anterior.ordem_servico_id, anterior.acao) != (usuario.pk, os_.pk, acao):
                    raise DadosInvalidos("Esta chave de envio já foi usada em outra ação.")
                return None, True
            return funcao(), False


class MaterialService:
    """
    Serviço de Materiais da arquitetura (Figura 1 do Lab 03): consumo por OS
    (RF15) e sinalização de falta (RF16). O controle de estoque com saldo por
    item está fora da versão 1 (Lab 03, seção 3, suposição 4).
    """

    # Status em que faz sentido registrar material: com o atendimento em curso
    # ou logo depois do check (o zelador costuma anotar ao terminar).
    STATUS_COM_CONSUMO = (StatusOS.EM_ANDAMENTO, StatusOS.AGUARDANDO_MATERIAL, StatusOS.CONCLUIDO)
    QUANTIDADE_MAXIMA = Decimal("9999")

    @classmethod
    def _quantidade(cls, valor):
        try:
            quantidade = Decimal(str(valor)).quantize(Decimal("0.01"))
        except (InvalidOperation, ValueError, TypeError):
            raise DadosInvalidos("Informe a quantidade com números, ex.: 2 ou 1,5.")
        if quantidade <= 0 or quantidade > cls.QUANTIDADE_MAXIMA:
            raise DadosInvalidos("A quantidade precisa ser maior que zero e no máximo 9.999.")
        return quantidade

    @classmethod
    def registrar_consumo(cls, os_, material, quantidade, autor):
        """
        Registra o material usado na OS (RF15): o zelador atribuído ou a
        coordenação. ConsumoMaterial é a classe de associação entre OS e
        material, com um registro por par (UNIQUE no banco): registrar de novo
        o mesmo material soma a quantidade.
        """
        quantidade = cls._quantidade(quantidade)
        if not PoliticaAcesso.pode_alterar(autor, os_):
            raise AcaoNaoPermitida("Só o zelador da OS ou a coordenação registram material.")
        with transaction.atomic():
            travada = OrdemServicoService._travar(os_)
            if travada.status not in cls.STATUS_COM_CONSUMO:
                raise TransicaoInvalida("Registre o material depois que o atendimento da OS começar.")
            consumo, criado = ConsumoMaterial.objects.select_for_update().get_or_create(
                ordem_servico=travada, material=material,
                defaults={"quantidade": quantidade, "registrado_por": autor},
            )
            if not criado:
                consumo.quantidade = F("quantidade") + quantidade
                consumo.registrado_por = autor
                consumo.save(update_fields=["quantidade", "registrado_por"])
                consumo.refresh_from_db()
        return consumo

    # ------------------------------------------------------------------
    # Falta de material (RF16)
    # ------------------------------------------------------------------
    @staticmethod
    def alertas_abertos():
        return AlertaFaltaMaterial.objects.filter(resolvido_em__isnull=True)

    @classmethod
    def sinalizar_falta(cls, os_, material, autor, observacao=""):
        """
        O zelador (ou a coordenação) avisa que falta um material (RF16):
        - a OS em andamento passa a AGUARDANDO_MATERIAL (Figura 3);
        - abre um alerta para a coordenação comprar (um por OS e material);
        - o material fica marcado como em falta (sinalizarFalta da Figura 2);
        - o texto opcional vira uma observação da OS (RF10).
        """
        if not PoliticaAcesso.pode_alterar(autor, os_):
            raise AcaoNaoPermitida("Só o zelador da OS ou a coordenação sinalizam falta de material.")
        with transaction.atomic():
            travada = OrdemServicoService._travar(os_)
            if travada.status == StatusOS.EM_ANDAMENTO:
                OrdemServicoService._transicionar(travada, StatusOS.AGUARDANDO_MATERIAL, autor)
            elif travada.status != StatusOS.AGUARDANDO_MATERIAL:
                raise TransicaoInvalida("A falta de material é sinalizada com o atendimento em andamento.")
            alerta, _ = AlertaFaltaMaterial.objects.get_or_create(
                ordem_servico=travada, material=material, resolvido_em__isnull=True,
                defaults={"sinalizado_por": autor},
            )
            Material.objects.filter(pk=material.pk).update(em_falta=True)
            observacao = (observacao or "").strip()
            if observacao:
                OrdemServicoService.adicionar_observacao(travada, observacao, autor)
        os_.refresh_from_db()
        return alerta

    @staticmethod
    def _atualizar_em_falta(materiais):
        """Material deixa de estar em falta quando não sobra nenhum alerta aberto dele."""
        for material in materiais:
            aberto = AlertaFaltaMaterial.objects.filter(material=material, resolvido_em__isnull=True).exists()
            Material.objects.filter(pk=material.pk).update(em_falta=aberto)

    @classmethod
    def retomar(cls, os_, autor):
        """
        "Material disponível" (Figura 3): AGUARDANDO_MATERIAL -> EM_ANDAMENTO,
        pelo zelador da OS ou pela coordenação. Os alertas desta OS são dados
        como resolvidos, porque ela não espera mais pelo material.
        """
        with transaction.atomic():
            travada = OrdemServicoService._travar(os_)
            OrdemServicoService._transicionar(travada, StatusOS.EM_ANDAMENTO, autor)
            abertos = list(travada.alertas_falta.filter(resolvido_em__isnull=True).select_related("material"))
            travada.alertas_falta.filter(pk__in=[a.pk for a in abertos]).update(resolvido_em=timezone.now())
            cls._atualizar_em_falta({a.material for a in abertos})
        os_.refresh_from_db()
        return os_

    @classmethod
    def material_reposto(cls, material, autor):
        """
        A coordenação comprou o material (RF16): resolve todos os alertas abertos
        dele e retoma as OS que só esperavam por ele. Devolve as OS retomadas.
        """
        if not (getattr(autor, "is_active", False) and autor.perfil == Perfil.COORDENACAO):
            raise AcaoNaoPermitida("Só a coordenação registra a reposição de material.")
        retomadas = []
        with transaction.atomic():
            abertos = list(cls.alertas_abertos().filter(material=material).select_related("ordem_servico"))
            cls.alertas_abertos().filter(pk__in=[a.pk for a in abertos]).update(resolvido_em=timezone.now())
            Material.objects.filter(pk=material.pk).update(em_falta=False)
            for os_id in {a.ordem_servico_id for a in abertos}:
                os_ = OrdemServico.objects.select_for_update().get(pk=os_id)
                espera_outro = os_.alertas_falta.filter(resolvido_em__isnull=True).exists()
                if os_.status == StatusOS.AGUARDANDO_MATERIAL and not espera_outro:
                    OrdemServicoService._transicionar(os_, StatusOS.EM_ANDAMENTO, autor)
                    retomadas.append(os_)
        return retomadas

    @classmethod
    def alertas_por_material(cls):
        """Alertas abertos agrupados por material, do mais antigo para o mais novo (página de compras)."""
        grupos = {}
        alertas = (cls.alertas_abertos()
                   .select_related("material", "ordem_servico__apartamento", "sinalizado_por")
                   .order_by("criado_em", "id"))
        for alerta in alertas:
            grupo = grupos.setdefault(alerta.material_id, {"material": alerta.material, "alertas": []})
            grupo["alertas"].append(alerta)
        return list(grupos.values())

    @staticmethod
    def consumo_no_periodo(dias=30):
        """Total consumido por material nos últimos ``dias`` (apoio à compra)."""
        desde = timezone.now() - timedelta(days=dias)
        return (ConsumoMaterial.objects.filter(registrado_em__gte=desde)
                .values("material__nome", "material__unidade_medida")
                .annotate(total=Sum("quantidade")).order_by("-total", "material__nome"))


class ApartamentoService:
    """Regras sobre a unidade habitacional (RF13)."""

    @staticmethod
    def definir_restricao(apartamento, com_restricao, autor):
        """
        Marca ou retira a restrição financeira da unidade (RF13). A lista de
        inadimplentes é mantida pela coordenação; não há integração automática
        nesta versão. Devolve True se o valor mudou.
        """
        if not (getattr(autor, "is_active", False) and autor.perfil == Perfil.COORDENACAO):
            raise AcaoNaoPermitida("Só a coordenação mantém a restrição financeira das unidades.")
        if apartamento.restricao_financeira == bool(com_restricao):
            return False
        apartamento.restricao_financeira = bool(com_restricao)
        apartamento.save(update_fields=["restricao_financeira"])  # o save() grava a data
        return True


class ConsultasService:
    """
    Serviço de Consultas da arquitetura (Figura 1 do Lab 03): histórico de OS
    por apartamento e identificação de problemas recorrentes (RF14).

    Reincidência: duas ou mais OS da mesma categoria no mesmo apartamento
    dentro da janela de 180 dias. Janela e limiar são uma proposta da equipe
    para validar com a PO (o RF14 não fixa os números).
    """

    JANELA_REINCIDENCIA_DIAS = 180
    LIMIAR_REINCIDENCIA = 2

    @classmethod
    def inicio_da_janela(cls):
        return timezone.now() - timedelta(days=cls.JANELA_REINCIDENCIA_DIAS)

    @staticmethod
    def historico_apartamento(apartamento):
        """Todas as OS da unidade (historicoOS() da Figura 2), da mais recente para a mais antiga.

        Inclui as abertas por moradores antigos e por terceiros: o histórico é da
        unidade, não da pessoa (ver MudancaApartamento)."""
        return (OrdemServico.objects.filter(apartamento=apartamento)
                .select_related("solicitante", "zelador").order_by("-aberta_em", "-id"))

    @classmethod
    def resumo_por_categoria(cls, apartamento):
        """Por categoria: total de OS e quantas caíram na janela, marcando a reincidência."""
        desde = cls.inicio_da_janela()
        linhas = (OrdemServico.objects.filter(apartamento=apartamento).values("categoria")
                  .annotate(total=Count("id"), recentes=Count("id", filter=Q(aberta_em__gte=desde)))
                  .order_by("-recentes", "-total", "categoria"))
        nomes = dict(Categoria.choices)
        return [
            {**linha, "nome": nomes.get(linha["categoria"], linha["categoria"]),
             "reincidente": linha["recentes"] >= cls.LIMIAR_REINCIDENCIA}
            for linha in linhas
        ]

    @classmethod
    def na_mesma_categoria(cls, os_):
        """Quantas OS do mesmo apartamento e da mesma categoria foram abertas na janela (inclui esta)."""
        return OrdemServico.objects.filter(
            apartamento_id=os_.apartamento_id, categoria=os_.categoria, aberta_em__gte=cls.inicio_da_janela(),
        ).count()

    @classmethod
    def apartamentos_com_mais_os(cls, limite=10):
        """Unidades com mais OS na janela: ponto de partida para achar problemas recorrentes."""
        desde = cls.inicio_da_janela()
        from .models import Apartamento

        return (Apartamento.objects.annotate(recentes=Count("ordemservico", filter=Q(ordemservico__aberta_em__gte=desde)))
                .filter(recentes__gt=0).order_by("-recentes", "bloco", "numero")[:limite])


class MoradiaService:
    """Troca de apartamento do morador, com registro da mudança."""

    @staticmethod
    def trocar_apartamento(usuario, novo_apartamento, autor):
        from .models import MudancaApartamento

        anterior = usuario.apartamento
        if anterior == novo_apartamento:
            return None
        with transaction.atomic():
            usuario.apartamento = novo_apartamento
            usuario.save(update_fields=["apartamento"])
            return MudancaApartamento.objects.create(
                usuario=usuario,
                apartamento_anterior=anterior,
                apartamento_novo=novo_apartamento,
                alterado_por=autor,
            )
