"""
Relatórios de OS (RF18 — incremento 3).

"Serviço de Consultas e Relatórios" da arquitetura (Figura 1 do Lab 03). Os
números saem de consultas agregadas sobre dados que o sistema já grava —
o DER previu isso ao guardar cada transição em historico_status e as datas
de abertura e conclusão na OS.

Convenções, para ler os números sem ambiguidade:

- o período considera a data de ABERTURA da OS (as OS abertas entre o
  início e o fim, inclusive) — o retrato do que entrou no período;
- tempo de atendimento = da abertura até a conclusão, só nas concluídas;
- o consumo de material considera a data do registro do consumo.
"""
import csv
from datetime import datetime, time, timedelta

from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Q, Sum
from django.utils import timezone

from .dominio import Categoria, Origem, Prioridade, StatusOS
from .maquina_estados import MaquinaEstadosOS
from .models import ConsumoMaterial, OrdemServico
from .servicos import ConsultasService

DURACAO_ATENDIMENTO = ExpressionWrapper(F("concluida_em") - F("aberta_em"), output_field=DurationField())


def duracao_legivel(duracao):
    """timedelta -> texto curto em português: "45 min", "5,5 h", "2,3 dias"."""
    if duracao is None:
        return "—"
    minutos = duracao.total_seconds() / 60
    if minutos < 60:
        return f"{max(1, round(minutos))} min"
    horas = minutos / 60
    if horas < 48:
        return f"{horas:.1f} h".replace(".", ",")
    return f"{horas / 24:.1f} dias".replace(".", ",")


def _com_percentual(linhas, total):
    """Acrescenta a fração de cada linha (para a largura da barra) e o percentual."""
    maior = max((linha["total"] for linha in linhas), default=0)
    for linha in linhas:
        linha["percentual"] = round(100 * linha["total"] / total) if total else 0
        linha["largura"] = max(1, round(100 * linha["total"] / maior)) if linha["total"] else 0
    return linhas


class RelatorioService:
    """Indicadores do atendimento num período (RF18)."""

    MAXIMO_DIAS = 366

    @staticmethod
    def intervalo(inicio, fim):
        """Datas (inclusive) -> [início 00:00, dia seguinte ao fim 00:00) no fuso do sistema."""
        fuso = timezone.get_current_timezone()
        de = timezone.make_aware(datetime.combine(inicio, time.min), fuso)
        ate = timezone.make_aware(datetime.combine(fim + timedelta(days=1), time.min), fuso)
        return de, ate

    @classmethod
    def ordens_do_periodo(cls, inicio, fim):
        de, ate = cls.intervalo(inicio, fim)
        return OrdemServico.objects.filter(aberta_em__gte=de, aberta_em__lt=ate)

    @staticmethod
    def _distribuicao(consulta, campo, rotulos, total):
        """Contagem por valor de um campo, na ordem do domínio, incluindo os zerados."""
        contagem = dict(consulta.order_by().values_list(campo).annotate(n=Count("id")))
        linhas = [{"codigo": codigo, "nome": nome, "total": contagem.get(codigo, 0)} for codigo, nome in rotulos]
        return _com_percentual(linhas, total)

    @classmethod
    def gerar(cls, inicio, fim):
        ordens = cls.ordens_do_periodo(inicio, fim)
        total = ordens.count()
        concluidas = ordens.filter(status=StatusOS.CONCLUIDO)
        finais = list(MaquinaEstadosOS.ESTADOS_FINAIS)

        por_categoria = _com_percentual([
            {
                "codigo": linha["categoria"],
                "nome": Categoria(linha["categoria"]).label,
                "total": linha["total"],
                "concluidas": linha["concluidas"],
                "tempo_medio": duracao_legivel(linha["tempo_medio"]),
            }
            for linha in ordens.order_by().values("categoria").annotate(
                total=Count("id"),
                concluidas=Count("id", filter=Q(status=StatusOS.CONCLUIDO)),
                tempo_medio=Avg(DURACAO_ATENDIMENTO, filter=Q(status=StatusOS.CONCLUIDO)),
            ).order_by("-total", "categoria")
        ], total)

        blocos = [(b, f"Bloco {b}") for b in "ABCDEFGHI"]
        por_bloco = [linha for linha in cls._distribuicao(ordens, "apartamento__bloco", blocos, total) if linha["total"]]

        por_zelador = [
            {
                "nome": linha["zelador__nome"],
                "atribuidas": linha["atribuidas"],
                "concluidas": linha["concluidas"],
                "tempo_medio": duracao_legivel(linha["tempo_medio"]),
            }
            for linha in ordens.filter(zelador__isnull=False).order_by().values("zelador__nome").annotate(
                atribuidas=Count("id"),
                concluidas=Count("id", filter=Q(status=StatusOS.CONCLUIDO)),
                tempo_medio=Avg(DURACAO_ATENDIMENTO, filter=Q(status=StatusOS.CONCLUIDO)),
            ).order_by("-concluidas", "zelador__nome")
        ]

        # Reincidência no período (RF14): mesma unidade e categoria, 2 ou mais OS.
        reincidencias = [
            {
                "apartamento": f"{linha['apartamento__bloco']}-{linha['apartamento__numero']}",
                "bloco": linha["apartamento__bloco"],
                "numero": linha["apartamento__numero"],
                "categoria": Categoria(linha["categoria"]).label,
                "total": linha["total"],
            }
            for linha in ordens.order_by().values("apartamento__bloco", "apartamento__numero", "categoria")
            .annotate(total=Count("id")).filter(total__gte=ConsultasService.LIMIAR_REINCIDENCIA)
            .order_by("-total", "apartamento__bloco", "apartamento__numero")[:10]
        ]

        de, ate = cls.intervalo(inicio, fim)
        consumo = (ConsumoMaterial.objects.filter(registrado_em__gte=de, registrado_em__lt=ate)
                   .values("material__nome", "material__unidade_medida")
                   .annotate(total=Sum("quantidade"), ordens=Count("ordem_servico", distinct=True))
                   .order_by("-total", "material__nome"))

        return {
            "inicio": inicio,
            "fim": fim,
            "total": total,
            "concluidas": concluidas.count(),
            "recusadas": ordens.filter(status=StatusOS.RECUSADO).count(),
            "em_aberto": ordens.exclude(status__in=finais).count(),
            "tempo_medio": duracao_legivel(concluidas.aggregate(media=Avg(DURACAO_ATENDIMENTO))["media"]),
            "por_status": cls._distribuicao(ordens, "status", StatusOS.choices, total),
            "por_categoria": por_categoria,
            "por_prioridade": cls._distribuicao(ordens, "prioridade", Prioridade.choices, total),
            "por_origem": cls._distribuicao(ordens, "origem", Origem.choices, total),
            "por_bloco": por_bloco,
            "por_zelador": por_zelador,
            "reincidencias": reincidencias,
            "consumo": list(consumo),
        }

    # ------------------------------------------------------------------
    # Exportação (planilha)
    # ------------------------------------------------------------------
    COLUNAS_CSV = [
        "Protocolo", "Aberta em", "Apartamento", "Categoria", "Prioridade", "Status", "Origem",
        "Aberta por", "Zelador", "Concluída em", "Tempo de atendimento (h)",
    ]

    @classmethod
    def escrever_csv(cls, destino, inicio, fim):
        """
        Grava as OS do período em CSV para abrir no Excel/Planilhas: separador
        ";" e vírgula decimal (padrão brasileiro) e BOM UTF-8 para os acentos.
        """
        destino.write("﻿")
        escritor = csv.writer(destino, delimiter=";")
        escritor.writerow(cls.COLUNAS_CSV)
        ordens = (cls.ordens_do_periodo(inicio, fim)
                  .select_related("apartamento", "solicitante", "zelador").order_by("aberta_em", "id"))
        for os_ in ordens:
            local = lambda d: timezone.localtime(d).strftime("%d/%m/%Y %H:%M") if d else ""  # noqa: E731
            horas = ""
            if os_.concluida_em:
                horas = f"{(os_.concluida_em - os_.aberta_em).total_seconds() / 3600:.1f}".replace(".", ",")
            escritor.writerow([
                os_.protocolo, local(os_.aberta_em), str(os_.apartamento), os_.get_categoria_display(),
                os_.get_prioridade_display(), os_.get_status_display(), os_.get_origem_display(),
                os_.solicitante.nome if os_.solicitante else (os_.nome_terceiro or ""),
                os_.zelador.nome if os_.zelador else "", local(os_.concluida_em), horas,
            ])
