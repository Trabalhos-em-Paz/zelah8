"""
Testes fuzz (Plano de Testes, Lab 05, seção 4: "Fuzz (planejado)").

Geram centenas de entradas aleatórias, inclusive lixo, e conferem
propriedades que devem valer para qualquer entrada, em vez de um resultado
específico. Os três alvos são os do plano: o normalizador de celular, o
protocolo da OS e os filtros do painel da coordenação.

As entradas vêm de um gerador com semente fixa, para que uma falha possa ser
reproduzida. Para variar as entradas, defina ZELAH8_FUZZ_SEMENTE.
"""
import os
import random
import re

from django.core.exceptions import ValidationError
from django.urls import reverse

from zeladoria.models import OrdemServico
from zeladoria.servicos import GeradorProtocolo
from zeladoria.validacoes import DDDS_VALIDOS, normalizar_celular

from .base import CenarioTestCase

SEMENTE = int(os.environ.get("ZELAH8_FUZZ_SEMENTE", "20261117"))

# Peças usadas para montar entradas: dígitos, separadores comuns, letras,
# acentos, emoji, caracteres de controle, NUL e pedaços de SQL e HTML.
PECAS = [
    "0", "1", "5", "9", "55", "12", "99999", "-", " ", "(", ")", "+", ".", "/",
    "a", "Z", "é", "ç", "º", "٣", "１", "😀", "\t", "\n", "\x00", "​",
    "'", '"', ";", "--", "%", "_", "\\", "<script>", "' OR '1'='1", "H8-",
]


def entrada_aleatoria(rnd, maximo=40):
    """Uma string montada com 0 a `maximo` peças sorteadas."""
    return "".join(rnd.choice(PECAS) for _ in range(rnd.randint(0, maximo)))


def celular_valido_digitado(rnd):
    """Um celular válido escrito de um dos jeitos que as pessoas digitam."""
    ddd = rnd.choice(sorted(DDDS_VALIDOS))
    numero = "9" + "".join(rnd.choice("0123456789") for _ in range(8))
    jeitos = [
        f"{ddd}{numero}",
        f"({ddd}) {numero[:5]}-{numero[5:]}",
        f"+55 {ddd} {numero[:5]}-{numero[5:]}",
        f"55{ddd}{numero}",
        f" {ddd} {numero[:5]} {numero[5:]} ",
    ]
    return rnd.choice(jeitos), f"+55{ddd}{numero}"


class FuzzCelularTests(CenarioTestCase):

    def test_entradas_aleatorias_nunca_quebram(self):
        """CT-X01 (RF17): 3000 entradas aleatórias no normalizador de celular: ou viram um celular válido, ou são recusadas com a mensagem de validação.

        Passos: sortear 3000 strings com dígitos, separadores, letras, acentos, emoji, caracteres de controle e trechos de SQL; normalizar cada uma.
        Esperado: nenhuma exceção além de ValidationError; toda saída aceita tem o formato +55 + DDD válido + 9 dígitos começando por 9.
        """
        rnd = random.Random(SEMENTE)
        formato = re.compile(r"^\+55(\d{2})9\d{8}$")
        aceitas = recusadas = 0
        for _ in range(3000):
            entrada = entrada_aleatoria(rnd)
            try:
                saida = normalizar_celular(entrada)
            except ValidationError:
                recusadas += 1
                continue
            except Exception as erro:  # qualquer outra exceção é defeito
                self.fail(f"Entrada {entrada!r} levantou {type(erro).__name__}: {erro}")
            aceitas += 1
            casamento = formato.match(saida)
            self.assertIsNotNone(casamento, f"{entrada!r} virou {saida!r}")
            self.assertIn(int(casamento.group(1)), DDDS_VALIDOS)
        self.assertGreater(recusadas, 0)

    def test_celulares_validos_sempre_aceitos(self):
        """CT-X02 (RF17): 1000 celulares válidos, digitados de jeitos diferentes, sempre viram o mesmo formato canônico.

        Passos: sortear DDD válido e número, escrever com ou sem parênteses, hífen, espaços e +55; normalizar.
        Esperado: todos aceitos, e a saída é exatamente +55DDDNÚMERO.
        """
        rnd = random.Random(SEMENTE + 1)
        for _ in range(1000):
            digitado, esperado = celular_valido_digitado(rnd)
            self.assertEqual(normalizar_celular(digitado), esperado, digitado)


class FuzzProtocoloTests(CenarioTestCase):

    def test_protocolos_gerados_respeitam_o_formato(self):
        """CT-X03 (RF02, RNF05): 2000 protocolos gerados seguem o formato e o alfabeto sem caracteres ambíguos.

        Passos: chamar o gerador 2000 vezes.
        Esperado: todos no formato H8- + 6 caracteres do alfabeto (sem 0, O, 1, I, L) e nenhum repetido.
        """
        formato = re.compile(r"^H8-[23456789ABCDEFGHJKMNPQRSTUVWXYZ]{6}$")
        gerados = [GeradorProtocolo.gerar() for _ in range(2000)]
        for protocolo in gerados:
            self.assertRegex(protocolo, formato)
        self.assertEqual(len(set(gerados)), len(gerados))

    def test_protocolo_aleatorio_na_url_nunca_quebra(self):
        """CT-X04 (RNF05): 300 protocolos inventados na URL do detalhe da OS respondem 404, nunca erro 500 nem a OS de outra pessoa.

        Passos: a Ana (moradora) abre /os/<lixo>/ com 300 textos aleatórios e com protocolos bem formados que não são dela.
        Esperado: sempre 404.
        """
        self.abrir_os_para(self.bruno)
        rnd = random.Random(SEMENTE + 2)
        alheios = list(OrdemServico.objects.values_list("protocolo", flat=True))
        self.entrar(self.ana)
        for i in range(300):
            if i % 10 == 0 and alheios:
                protocolo = rnd.choice(alheios)
            else:
                protocolo = entrada_aleatoria(rnd, 12).replace("/", "").replace("\x00", "") or "x"
            with self.subTest(protocolo=protocolo):
                resposta = self.client.get(reverse("detalhe_os", args=[protocolo]))
                self.assertEqual(resposta.status_code, 404)


class FuzzPainelTests(CenarioTestCase):

    CAMPOS = ["q", "status", "categoria", "bloco", "apartamento", "zelador", "prioridade", "ordem",
              "restricao", "pagina"]
    VALIDOS = {
        "status": [c for c, _ in OrdemServico.STATUS_CHOICES],
        "categoria": [c for c, _ in OrdemServico.CATEGORIA_CHOICES],
        "prioridade": [c for c, _ in OrdemServico.PRIORIDADE_CHOICES],
        "bloco": list("ABCDEFGHI"),
        "apartamento": ["A-101", "b202", "I-109", "Z-999"],
        "zelador": ["sem", "1", "999999"],
        "ordem": ["", "prioridade"],
        "restricao": ["on", "1"],
        "pagina": ["1", "2", "999", "-1", "0"],
    }

    def test_filtros_aleatorios_nunca_quebram(self):
        """CT-X05 (RF03, RNF05): 400 combinações aleatórias de filtros do painel, válidos e inválidos, sempre respondem 200 e só listam OS existentes.

        Passos: a Ivonete (coordenação) abre o painel com 400 combinações sorteadas de filtros, misturando valores válidos, lixo, textos longos, aspas e trechos de SQL.
        Esperado: sempre 200; o total exibido nunca passa do total de OS; filtro inválido é ignorado em vez de gerar erro.
        """
        for _ in range(3):
            self.abrir_os_para(self.ana)
        self.abrir_os_para(self.bruno, categoria="ELETRICA")
        total_os = OrdemServico.objects.count()
        rnd = random.Random(SEMENTE + 3)
        self.entrar(self.ivonete)
        for _ in range(400):
            filtros = {}
            for campo in rnd.sample(self.CAMPOS, rnd.randint(1, len(self.CAMPOS))):
                if campo in self.VALIDOS and rnd.random() < 0.5:
                    filtros[campo] = rnd.choice(self.VALIDOS[campo])
                else:
                    filtros[campo] = entrada_aleatoria(rnd, 60)
            with self.subTest(filtros=filtros):
                resposta = self.client.get(reverse("painel_coordenacao"), filtros)
                self.assertEqual(resposta.status_code, 200)
                self.assertLessEqual(resposta.context["total"], total_os)
