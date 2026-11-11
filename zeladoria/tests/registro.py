"""
Executor de testes que registra o resultado de cada caso em JSON (Lab 06).

O Plano de Testes (Lab 05, seção 10) pede que os resultados do Laboratório 06
sejam evidências reproduzíveis, ligadas ao commit testado. Este executor roda
a suíte como o normal e, ao final, grava um JSON com, para cada teste: o ID do
caso (CT-xxx) e o texto do docstring, o resultado, a mensagem de falha e a
duração; e, para a execução: data, commit, versões e totais.

    python manage.py test zeladoria \\
        --testrunner zeladoria.tests.registro.ExecutorComRegistro \\
        --resultados docs/testes/resultados.json

O JSON alimenta ferramentas/planilha_testes.py, que monta a planilha do Lab 06.
Sem --resultados, comporta-se exatamente como o executor padrão do Django.
"""
import json
import platform
import subprocess
import sys
import time
import unittest
from datetime import datetime
from pathlib import Path

import django
from django.db import connection
from django.test.runner import DiscoverRunner
from django.utils import timezone

RAIZ = Path(__file__).resolve().parents[2]


def _commit():
    try:
        saida = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=RAIZ,
                               capture_output=True, text=True, timeout=10)
        return saida.stdout.strip() or "desconhecido"
    except (OSError, subprocess.SubprocessError):
        return "desconhecido"


def _sistema():
    """Nome do sistema operacional. No Windows 11 o platform.release() ainda diz "10"."""
    nome = platform.system()
    if nome == "Windows":
        try:
            if int(platform.version().split(".")[2]) >= 22000:
                return "Windows 11"
        except (IndexError, ValueError):
            pass
    return f"{nome} {platform.release()}"


class ResultadoComRegistro(unittest.TextTestResult):
    """TextTestResult que também guarda resultado, mensagem e duração de cada teste."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.registros = {}
        self._inicio = {}

    def _registrar(self, teste, resultado, mensagem=""):
        identificador = teste.id()
        if " " in identificador:  # erro em setUpClass etc.: "setUpClass (modulo.Classe)"
            identificador = identificador.split("(")[-1].rstrip(")") + "." + identificador.split(" ")[0]
        documento = getattr(teste, "_testMethodDoc", None) or ""
        classe = type(teste)
        anterior = self.registros.get(identificador, {})
        self.registros[identificador] = {
            "id": identificador,
            "modulo": classe.__module__,
            "classe": classe.__name__,
            "bases": [c.__name__ for c in classe.__mro__[1:6]],
            "metodo": getattr(teste, "_testMethodName", ""),
            "docstring": documento.strip(),
            # Um teste com falha num subTest e sucesso no fim fica com a falha.
            "resultado": anterior.get("resultado") if anterior.get("resultado") in ("falhou", "erro") else resultado,
            "mensagem": (anterior.get("mensagem", "") + "\n" + mensagem).strip()[:2000],
            "duracao_s": round(time.perf_counter() - self._inicio.get(identificador, time.perf_counter()), 3),
        }

    def startTest(self, teste):
        self._inicio[teste.id()] = time.perf_counter()
        super().startTest(teste)

    def addSuccess(self, teste):
        super().addSuccess(teste)
        if teste.id() not in self.registros:
            self._registrar(teste, "passou")

    def addFailure(self, teste, erro):
        super().addFailure(teste, erro)
        self._registrar(teste, "falhou", self._exc_info_to_string(erro, teste))

    def addError(self, teste, erro):
        super().addError(teste, erro)
        self._registrar(teste, "erro", self._exc_info_to_string(erro, teste))

    def addSkip(self, teste, motivo):
        super().addSkip(teste, motivo)
        self._registrar(teste, "pulado", str(motivo))

    def addExpectedFailure(self, teste, erro):
        super().addExpectedFailure(teste, erro)
        self._registrar(teste, "falha_esperada", self._exc_info_to_string(erro, teste))

    def addUnexpectedSuccess(self, teste):
        super().addUnexpectedSuccess(teste)
        self._registrar(teste, "sucesso_inesperado")

    def addSubTest(self, teste, subteste, erro):
        super().addSubTest(teste, subteste, erro)
        if erro is not None:
            falhou = issubclass(erro[0], teste.failureException)
            self._registrar(teste, "falhou" if falhou else "erro",
                            f"{subteste._subDescription()}: {self._exc_info_to_string(erro, teste)}")


class ExecutorComRegistro(DiscoverRunner):
    """DiscoverRunner com a opção --resultados <arquivo.json>."""

    def __init__(self, resultados=None, **kwargs):
        super().__init__(**kwargs)
        self.arquivo_resultados = resultados
        self._iniciado_em = None

    @classmethod
    def add_arguments(cls, parser):
        super().add_arguments(parser)
        parser.add_argument("--resultados", help="Grava o resultado de cada caso neste arquivo JSON (Lab 06).")

    def get_resultclass(self):
        return ResultadoComRegistro if self.arquivo_resultados else super().get_resultclass()

    def run_suite(self, suite, **kwargs):
        self._iniciado_em = timezone.localtime()
        inicio = time.perf_counter()
        resultado = super().run_suite(suite, **kwargs)
        if self.arquivo_resultados and isinstance(resultado, ResultadoComRegistro):
            self._gravar(resultado, time.perf_counter() - inicio)
        return resultado

    def _gravar(self, resultado, duracao):
        casos = sorted(resultado.registros.values(), key=lambda r: r["id"])
        totais = {}
        for caso in casos:
            totais[caso["resultado"]] = totais.get(caso["resultado"], 0) + 1
        versao = getattr(connection, "pg_version", None)  # PostgreSQL: ex. 160001 = 16.1
        versao_banco = f"PostgreSQL {versao // 10000}.{versao % 10000}" if versao else connection.vendor
        dados = {
            "execucao": {
                "data": self._iniciado_em.isoformat(timespec="seconds"),
                "commit": _commit(),
                "comando": " ".join(sys.argv),
                "duracao_s": round(duracao, 1),
                "python": platform.python_version(),
                "django": django.get_version(),
                "banco": versao_banco,
                "sistema": _sistema(),
                "testes_executados": resultado.testsRun,
                "totais": totais,
                "gerado_em": datetime.now().isoformat(timespec="seconds"),
            },
            "casos": casos,
        }
        destino = Path(self.arquivo_resultados)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
        self.log(f"Resultados gravados em {destino} ({len(casos)} casos).")
