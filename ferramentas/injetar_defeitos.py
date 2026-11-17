"""
Injeção de defeitos (Plano de Testes, Lab 05, seção 3.2): avalia se a suíte
detecta erros reais.

Cada defeito é aplicado numa cópia descartável do projeto, fora do
repositório; a suíte roda nessa cópia com o ExecutorComRegistro e anotamos
quais casos falharam. A cópia é apagada em seguida: o código do sistema não
é alterado.

    python ferramentas/injetar_defeitos.py      # grava docs/testes/injecao_defeitos.json

Precisa do mesmo banco usado pela suíte (variáveis DB_* ou DATABASE_URL).
"""
import json, os, re, shutil, subprocess, sys
from pathlib import Path

import tempfile

ORIGEM = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.gettempdir()) / "zelah8_injecao"
SAIDA = ORIGEM / "docs" / "testes" / "injecao_defeitos.json"

DEFEITOS = [
    ("INJ-01", "Morador passa a ver as OS de todos (quebra a confidencialidade, RNF05)",
     "zeladoria/servicos.py", "return consulta.filter(solicitante=usuario)", "return consulta"),
    ("INJ-02", "Zelador passa a ver todas as OS, não só as atribuídas (RF08, RNF05)",
     "zeladoria/servicos.py", "return consulta.filter(zelador=usuario)", "return consulta"),
    ("INJ-03", "Protocolo volta a usar caracteres ambíguos (0/O, 1/I/L) (RF02)",
     "zeladoria/servicos.py", 'ALFABETO = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"', 'ALFABETO = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"'),
    ("INJ-04", "Máquina de estados aceita Recebido → Concluído sem atendimento (RF07)",
     "zeladoria/maquina_estados.py", "S.AGUARDANDO_ANALISE: frozenset({P.COORDENACAO}),",
     "S.AGUARDANDO_ANALISE: frozenset({P.COORDENACAO}),\n            S.CONCLUIDO: frozenset({P.COORDENACAO}),"),
    ("INJ-05", "Celular com DDD inexistente passa a ser aceito (RF17)",
     "zeladoria/validacoes.py", 'if ddd not in DDDS_VALIDOS or not numero.startswith("9"):', 'if not numero.startswith("9"):'),
    ("INJ-06", "Reenvio do check do zelador executa a ação de novo (idempotência, RNF03)",
     "zeladoria/servicos.py", "return None, True", "return funcao(), True"),
    ("INJ-07", "Domínio do e-mail conferido com endswith: aceita x@falsoga.ita.br (cadastro)",
     "zeladoria/forms.py", "if dominios and dominio not in dominios:",
     "if dominios and not any(dominio.endswith(d) for d in dominios):"),
]


def rodar(defeito):
    ident, descricao, arquivo, antes, depois = defeito
    pasta = TMP / ident
    if pasta.exists():
        shutil.rmtree(pasta)
    shutil.copytree(ORIGEM, pasta, ignore=shutil.ignore_patterns(".git", "__pycache__", "staticfiles"))
    alvo = pasta / arquivo
    texto = alvo.read_text(encoding="utf-8")
    assert texto.count(antes) == 1, (ident, "trecho não é único")
    alvo.write_text(texto.replace(antes, depois), encoding="utf-8")
    json_res = pasta / "res.json"
    env = dict(os.environ)
    proc = subprocess.run(
        [sys.executable, "manage.py", "test", "zeladoria", "--noinput",
         "--testrunner", "zeladoria.tests.registro.ExecutorComRegistro", "--resultados", str(json_res)],
        cwd=pasta, env=env, capture_output=True, text=True, timeout=900)
    dados = json.loads(json_res.read_text(encoding="utf-8"))
    falhos = []
    for c in dados["casos"]:
        if c["resultado"] not in ("passou", "pulado"):
            ct = re.match(r"(CT-[A-Z]\d{2})", c["docstring"] or "")
            falhos.append({"ct": ct.group(1) if ct else c["metodo"], "resultado": c["resultado"],
                           "teste": c["id"].rsplit(".", 2)[-2] + "." + c["metodo"],
                           "mensagem": (c["mensagem"] or "").strip().splitlines()[-1][:200] if c["mensagem"] else ""})
    shutil.rmtree(pasta)
    return {"id": ident, "descricao": descricao, "arquivo": arquivo, "antes": antes, "depois": depois,
            "executados": dados["execucao"]["testes_executados"], "totais": dados["execucao"]["totais"],
            "detectado": bool(falhos), "casos_que_falharam": falhos}


if __name__ == "__main__":
    resultados = {"commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ORIGEM,
                                           capture_output=True, text=True).stdout.strip(),
                  "defeitos": [rodar(d) for d in DEFEITOS]}
    for r in resultados["defeitos"]:
        print(r["id"], "DETECTADO" if r["detectado"] else "NÃO DETECTADO", r["totais"],
              sorted({f["ct"] for f in r["casos_que_falharam"]}))
    SAIDA.write_text(json.dumps(resultados, ensure_ascii=False, indent=2), encoding="utf-8")
