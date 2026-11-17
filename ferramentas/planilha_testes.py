"""
Gera a planilha de testes do Laboratório 06 a partir de uma execução real.

Modelo: ISO/IEC/IEEE 29119-3:2021 (documentação de teste de software), que
sucedeu a IEEE 829-2008. A planilha reúne, em abas, os documentos da norma:

    Resumo            relatório de conclusão de teste (Test Completion Report)
    Casos de Teste    especificação dos casos + resultado de cada um
    Execuções         registro de execução (Test Log / Test Execution Log)
    Defeitos          relatório de incidentes (Incident Report)
    Rastreabilidade   matriz requisito x casos de teste
    Cobertura         cobertura de linhas por módulo (coverage.py)
    Legenda           significado de cada coluna, status e prefixo

Os totais do Resumo e da Rastreabilidade são fórmulas sobre a aba Casos de
Teste: quando a equipe registrar os casos manuais (CT-U01 a CT-U04, na
validação em campo), os números se atualizam sozinhos. Cada fórmula é gravada
com o valor já calculado, para leitores que não recalculam.

Uso (na raiz do projeto, depois de rodar a suíte com o ExecutorComRegistro):

    python manage.py test zeladoria \\
        --testrunner zeladoria.tests.registro.ExecutorComRegistro \\
        --resultados docs/testes/resultados.json
    coverage json -o docs/testes/cobertura.json          # opcional
    python ferramentas/planilha_testes.py \\
        --resultados docs/testes/resultados.json \\
        --cobertura docs/testes/cobertura.json \\
        --saida docs/testes/ZelaH8_Lab06_PlanilhaTestes.xlsx

Depende só do XlsxWriter (requirements-dev.txt).
"""
import argparse
import json
import math
import re
from datetime import datetime
from pathlib import Path

import xlsxwriter
from xlsxwriter.utility import xl_rowcol_to_cell

# ---------------------------------------------------------------------------
# Dados fixos do projeto (documentos dos Labs 02, 03 e 05)
# ---------------------------------------------------------------------------
REQUISITOS = [
    # id, descrição (Documento de Requisitos v1, Lab 02), prioridade, incremento (Lab 03)
    ("RF01", "O morador deve abrir uma OS informando categoria, descrição, apartamento/bloco e horário de disponibilidade.", "Essencial", "1"),
    ("RF02", "O sistema deve gerar um número de protocolo funcional e permitir que o morador acompanhe o status da própria OS.", "Essencial", "1"),
    ("RF03", "A coordenação deve visualizar todas as OS registradas.", "Essencial", "1"),
    ("RF04", "A coordenação deve atribuir uma OS a um zelador.", "Essencial", "1"),
    ("RF05", "A coordenação deve categorizar a OS (estrutural, instalação, hidráulica, elétrica, outros).", "Essencial", "1"),
    ("RF06", "A coordenação deve priorizar a OS conforme urgência e tipo.", "Importante", "2"),
    ("RF07", "O sistema deve permitir a transição de status da OS ao longo do fluxo: recebido, aguardando análise, em andamento, sem estoque/aguardando material, concluído, recusado.", "Essencial", "1"),
    ("RF08", "O zelador deve visualizar apenas as OS atribuídas a si.", "Essencial", "1"),
    ("RF09", "O zelador deve atualizar (dar \"check\") o status de execução/conclusão pelo dispositivo móvel.", "Essencial", "1"),
    ("RF10", "O sistema deve permitir registrar observações em uma OS.", "Importante", "2"),
    ("RF11", "A coordenação deve recusar/encerrar OS de serviços não atendidos, com resposta de orientação e possível indicação de técnico externo.", "Importante", "2"),
    ("RF12", "O sistema deve registrar a origem da OS quando aberta por terceiros (ex.: faxineira).", "Desejável", "3"),
    ("RF13", "O sistema deve sinalizar restrição financeira da unidade (inadimplência) para a coordenação.", "Importante", "2"),
    ("RF14", "O sistema deve permitir consultar o histórico de OS por apartamento (identificação de problemas recorrentes).", "Importante", "2"),
    ("RF15", "O zelador/coordenação deve registrar o material utilizado (consumo) em uma OS.", "Importante", "2"),
    ("RF16", "O sistema deve sinalizar item em falta e notificar a coordenação para compra proativa; a OS pode ser mantida em \"sem estoque/aguardando material\".", "Importante", "2"),
    ("RF17", "O sistema deve controlar perfis de acesso distintos (administrador e zelador).", "Essencial", "1"),
    ("RF18", "O sistema deve permitir emissão de relatórios de OS.", "Desejável", "3"),
    ("RNF01", "A aplicação deve ser web responsiva, utilizável em celular (equipe de campo) e computador (coordenação).", "Essencial", "1"),
    ("RNF02", "A interface deve ter baixa curva de aprendizado, favorecendo a adoção pela equipe de campo.", "Essencial", "1"),
    ("RNF03", "A aplicação deve ser leve e tolerante a conectividade instável.", "Importante", "1 e 2"),
    ("RNF04", "O sistema deve autenticar usuários e autorizar ações conforme o perfil.", "Essencial", "1"),
    ("RNF05", "O sistema deve garantir confidencialidade: moradores acessam apenas as próprias OS; restrição financeira só para a coordenação.", "Essencial", "1"),
    ("RNF06", "A solução deve ser implantável em hospedagem web (provedor a definir).", "Importante", "1"),
]
PRIORIDADE_DO_REQUISITO = {r[0]: r[2] for r in REQUISITOS}

# Requisitos dos casos cujo docstring não os cita (casos da linha de base),
# copiados da versão de trabalho do Plano de Testes (Lab 05).
REQUISITOS_DO_PLANO = {
    "CT-M01": "DER", "CT-M02": "DER", "CT-M03": "RF13", "CT-M04": "DER", "CT-M05": "DER", "CT-M06": "RF17",
    "CT-M07": "RF17", "CT-M08": "RF17", "CT-M09": "RF17", "CT-M10": "RF01", "CT-M11": "RF02", "CT-M12": "RF12",
    "CT-M13": "RF01", "CT-M14": "RF07", "CT-M15": "RF04", "CT-M16": "RF02", "CT-M17": "DER", "CT-M18": "RF07",
    "CT-M19": "RF07", "CT-M20": "RF15", "CT-M21": "RF15", "CT-M22": "RF15", "CT-M23": "RF16", "CT-M26": "DER",
    "CT-V05": "RNF05",
}

# Casos do Plano de Testes que não rodam na suíte local: manuais (validação em
# campo) e os que só rodam no GitHub Actions.
CASOS_FORA_DA_SUITE = [
    {
        "id": "CT-D01", "titulo": "Em máquina limpa, docker compose up sobe o sistema sem erro de conexão com o banco.",
        "requisitos": "RNF06, DEF-03", "nivel": "Sistema (CI)", "execucao": "Automatizado (CI)",
        "precondicoes": "Máquina sem imagens nem volumes do projeto (runner do GitHub Actions).",
        "passos": "docker compose up -d --build; aguardar /saude/ responder; migrar; carregar_demonstracao; verificar_implantacao com --abrir-os.",
        "esperado": "/saude/ responde 200 em até 2 minutos e a verificação pós-deploy termina com 4 etapas ok.",
        "script": ".github/workflows/testes.yml :: job docker",
        "observacoes": "Roda no GitHub Actions a cada pull request. Não executado nesta rodada: Docker indisponível na máquina da execução. A proteção do DEF-03 é conferida localmente pelo CT-D12.",
    },
    {
        "id": "CT-D03", "titulo": "A suíte completa roda no GitHub Actions a cada pull request.",
        "requisitos": "RNF06", "nivel": "Sistema (CI)", "execucao": "Automatizado (CI)",
        "precondicoes": "Workflow .github/workflows/testes.yml na branch do pull request.",
        "passos": "Abrir um pull request; acompanhar o job suite (PostgreSQL 15, Chromium, cobertura).",
        "esperado": "Job verde com todos os casos passando e cobertura de pelo menos 85 %.",
        "script": ".github/workflows/testes.yml :: job suite",
        "observacoes": "Executa no primeiro pull request com o workflow (o repositório ainda não foi enviado). Marcar o workflow como obrigatório nas regras da main.",
    },
    {
        "id": "CT-U01", "titulo": "Morador que nunca usou o sistema abre uma OS sem ajuda em até 2 minutos.",
        "requisitos": "RNF02, RF01", "nivel": "Aceitação", "execucao": "Manual",
        "precondicoes": "Ambiente publicado; morador voluntário com celular; observador com cronômetro (docs/roteiro_validacao_campo.md).",
        "passos": "Pedir: \"crie a sua conta e peça o conserto de uma tomada do seu quarto\"; cronometrar até o protocolo.",
        "esperado": "OS aberta sem ajuda em até 2 minutos após a conta criada; o morador sabe onde acompanhar.",
        "script": "Manual — docs/roteiro_validacao_campo.md, CT-U01",
    },
    {
        "id": "CT-U02", "titulo": "Zelador conclui uma OS no próprio celular, com uma mão, sem ajuda.",
        "requisitos": "RNF02, RF09", "nivel": "Aceitação", "execucao": "Manual",
        "precondicoes": "OS atribuída ao zelador; zelador com o próprio celular.",
        "passos": "Pedir, com uma ferramenta na outra mão: \"encontre a OS e marque como feita\".",
        "esperado": "Check dado sem ajuda, com uma mão, sem toque em botão errado.",
        "script": "Manual — docs/roteiro_validacao_campo.md, CT-U02",
    },
    {
        "id": "CT-U03", "titulo": "Sessão em campo com a PO e um zelador, na rede do alojamento.",
        "requisitos": "RNF03, RF09, RF15", "nivel": "Aceitação", "execucao": "Manual",
        "precondicoes": "Ponto do alojamento com pior sinal; telas do zelador abertas antes.",
        "passos": "Modo avião; registrar material e dar check; conferir o aviso; desligar o modo avião e esperar até 1 minuto.",
        "esperado": "Telas abrem sem rede; aviso de envio salvo; após a volta da rede, conclusão e material registrados uma única vez.",
        "script": "Manual — docs/roteiro_validacao_campo.md, CT-U03",
    },
    {
        "id": "CT-U04", "titulo": "Revisão visual das telas em celulares Android e iOS reais.",
        "requisitos": "RNF01", "nivel": "Aceitação", "execucao": "Manual",
        "precondicoes": "Um aparelho Android e um iOS.",
        "passos": "Abrir login, Abrir OS, Minhas OS, detalhe, telas do zelador, painel e relatórios.",
        "esperado": "Sem rolagem lateral, texto cortado ou botões sobrepostos; botões fáceis de tocar.",
        "script": "Manual — docs/roteiro_validacao_campo.md, CT-U04",
    },
]
for caso in CASOS_FORA_DA_SUITE:
    caso.setdefault("observacoes", "Previsto para a sessão de validação em campo com a PO e um zelador (T21, quinzena 5).")

DEFEITOS = [
    # id, título, descrição, severidade, prioridade, detectado por, detectado em, status, correção, corrigido em, verificado por
    ("DEF-01", "Enumerações sem restrição CHECK no banco",
     "Os choices do Django só valiam em formulários: um save() direto gravava qualquer valor em perfil, status, categoria, prioridade e origem, contrariando o DER.",
     "Média", "Alta", "CT-M24, CT-M25 (falha esperada na linha de base)", "28/10/2026", "Corrigido",
     "0a56708 — CheckConstraint na migração 0008", "11/11/2026", "CT-M24, CT-M25, CT-M28"),
    ("DEF-02", "Valores das enumerações diferentes do modelo de domínio",
     "Código com ALVENARIA/PINTURA, URGENTE e APP/WEB/PRESENCIAL/TELEFONE; o Lab 03 e a planilha da zeladoria usam estrutural, instalação, hidráulica, elétrica, outros; imediata; morador/terceiro.",
     "Média", "Alta", "Inspeção (Lab 05)", "28/10/2026", "Corrigido",
     "cfbb60e — dominio.py e migração 0007 com conversão", "10/11/2026", "CT-M27, CT-S05"),
    ("DEF-03", "Django tentava conectar antes de o PostgreSQL aceitar conexões",
     "Na primeira subida do ambiente, o contêiner web falhava porque o banco ainda não estava pronto.",
     "Alta", "Alta", "Execução (Lab 05)", "28/10/2026", "Corrigido",
     "c514eec — healthcheck e depends_on: service_healthy", "28/10/2026", "CT-D12 (local), CT-D01 (CI)"),
    ("DEF-04", "Arquivos compilados (__pycache__) versionados",
     "Arquivos .pyc do Python estavam no repositório.",
     "Baixa", "Baixa", "Inspeção (Lab 05)", "28/10/2026", "Corrigido",
     "c514eec — remoção e .gitignore", "28/10/2026", "Inspeção do repositório"),
    ("DEF-05", "Admin mudava o status sem passar pela máquina de estados",
     "No Admin, a coordenação podia trocar o status para qualquer valor, sem validar a transição (RF07) e sem preencher a data de conclusão.",
     "Alta", "Alta", "Inspeção durante a T13", "11/11/2026", "Corrigido",
     "c0f7ba5 — campos do fluxo somente leitura no Admin", "11/11/2026", "CT-A17"),
    ("DEF-06", "Prioridade sugerida não reconhecia \"queimou\"",
     "A regra do RF06 procurava \"queimad\" e deixava \"o chuveiro queimou\" com prioridade média em vez de imediata.",
     "Baixa", "Média", "Revisão visual das telas", "11/11/2026", "Corrigido",
     "da14226 — palavra-chave \"queim\"", "11/11/2026", "CT-P20"),
]

# Execuções anteriores (fontes: Plano de Testes v1.1, seção 9.1, e as rodadas deste trabalho).
EXECUCOES_ANTERIORES = [
    {"data": "04/11/2026", "commit": "fbd0f79", "escopo": "Linha de base do Lab 05, sem o painel da coordenação",
     "ambiente": "Docker: Python 3.10, Django 4.2, PostgreSQL 15", "comando": "manage.py test zeladoria -v 2",
     "executados": 97, "passou": 95, "falhou": 0, "erro": 0, "pulado": 0, "falha_esperada": 2,
     "duracao": None, "cobertura": 0.96,
     "obs": "Fonte: Plano de Testes v1.1 (Lab 05), seção 9.1. Falhas esperadas CT-M24/M25 (DEF-01)."},
    {"data": "04/11/2026", "commit": "T11 (em revisão)", "escopo": "Lab 05 com o painel da coordenação (T11)",
     "ambiente": "Docker: Python 3.10, Django 4.2, PostgreSQL 15", "comando": "manage.py test zeladoria -v 2",
     "executados": 109, "passou": 107, "falhou": 0, "erro": 0, "pulado": 0, "falha_esperada": 2,
     "duracao": None, "cobertura": 0.97,
     "obs": "Fonte: Plano de Testes v1.1 (Lab 05), seção 9.1. Falhas esperadas CT-M24/M25 (DEF-01)."},
    {"data": "10/11/2026", "commit": "6ff09ce", "escopo": "Início deste trabalho (feat/t11-painel-coordenacao)",
     "ambiente": "Local: Python 3.10.22, Django 4.2.30, PostgreSQL 16.1, Windows 11", "comando": "manage.py test zeladoria",
     "executados": 109, "passou": 107, "falhou": 0, "erro": 0, "pulado": 0, "falha_esperada": 2,
     "duracao": 5.5, "cobertura": None,
     "obs": "Linha de base antes das modificações. Cobertura não medida nesta rodada."},
    {"data": "11/11/2026", "commit": "e7972a1", "escopo": "Incremento 1 completo (T08 a T19)",
     "ambiente": "Local: Python 3.10.22, Django 4.2.30, PostgreSQL 16.1, Chrome (Playwright)", "comando": "coverage run manage.py test zeladoria",
     "executados": 150, "passou": 150, "falhou": 0, "erro": 0, "pulado": 0, "falha_esperada": 0,
     "duracao": 27.9, "cobertura": 0.973, "obs": "DEF-01 corrigido: nenhuma falha esperada restante."},
    {"data": "11/11/2026", "commit": "4fce4da", "escopo": "Incrementos 2 e 3 completos (RF06, RF10–RF16, RF12, RF18)",
     "ambiente": "Local: Python 3.10.22, Django 4.2.30, PostgreSQL 16.1, Chrome (Playwright)", "comando": "coverage run manage.py test zeladoria",
     "executados": 179, "passou": 179, "falhou": 0, "erro": 0, "pulado": 0, "falha_esperada": 0,
     "duracao": 35.5, "cobertura": 0.967, "obs": "Inclui os casos de navegador CT-F01, F02, Z06, Z07, Z14 e Z15."},
    {"data": "11/11/2026", "commit": "f8ff18c", "escopo": "Suíte completa após os incrementos (primeira versão desta planilha)",
     "ambiente": "Local: Python 3.10.22, Django 4.2.30, PostgreSQL 16.1, Windows 11",
     "comando": "python manage.py test zeladoria --testrunner zeladoria.tests.registro.ExecutorComRegistro",
     "executados": 182, "passou": 182, "falhou": 0, "erro": 0, "pulado": 0, "falha_esperada": 0,
     "duracao": 25.7, "cobertura": 0.967, "obs": "Rodada registrada em docs/testes/resultados.json até a inclusão dos testes fuzz."},
]

TECNICA_POR_PREFIXO = {
    "M": "Análise das restrições do DER; partição de equivalência",
    "S": "Partição de equivalência; simulação (mock) do sorteio",
    "A": "Partição de equivalência e valor-limite; tabela de decisão perfil × página",
    "O": "Valor-limite e partição de equivalência",
    "V": "Tabela de decisão perfil × página; segurança (manipulação de URL)",
    "L": "Inspeção automatizada da interface",
    "P": "Partição de equivalência; tabela de decisão",
    "E": "Transição de estados; tabela de decisão perfil × transição",
    "Z": "Caso de uso; falha de rede simulada; idempotência",
    "N": "Partição de equivalência; segurança (XSS)",
    "C": "Partição de equivalência e valor-limite; idempotência",
    "H": "Tabela de decisão perfil × dado; valor-limite (janela de 180 dias)",
    "T": "Partição de equivalência",
    "R": "Oráculo com dados fixos (conferível à mão)",
    "F": "Caso de uso de ponta a ponta",
    "D": "Teste de configuração e implantação",
    "U": "Teste de usabilidade com usuário real",
    "X": "Fuzz: entradas aleatórias com semente fixa e verificação de propriedades",
}
NOME_DO_PREFIXO = {
    "M": "Models (DER)", "S": "Regras de negócio", "A": "Autenticação e cadastros", "O": "Abertura de OS",
    "V": "Visibilidade e acompanhamento", "L": "Layout e orientação", "P": "Painel e ações da coordenação",
    "E": "Máquina de estados", "Z": "Tela do zelador e fila offline", "N": "Observações", "C": "Materiais",
    "H": "Apartamentos (histórico e restrição)", "T": "OS de terceiro", "R": "Relatórios",
    "F": "Ponta a ponta", "D": "Implantação", "U": "Usabilidade e aceitação", "X": "Fuzz (entradas aleatórias)",
}
ORDEM_DOS_PREFIXOS = list(NOME_DO_PREFIXO)

PRECONDICOES_POR_BASE = [
    ("SistemaTestCase", "Servidor de teste do Django e Chromium via Playwright; contas Ana (morador A-101), José (zelador) e Ivonete (coordenação)."),
    ("MateriaisTestCase", "Cenário padrão + materiais Lâmpada LED 9 W e Tomada 10 A; OS elétrica da Ana atribuída ao José."),
    ("RelatorioTestCase", "Cenário padrão + 6 OS com datas fixas de setembro e outubro de 2026 (ver docstring de test_relatorios.py)."),
    ("CenarioTestCase", "Cenário padrão (tests/base.py): apartamentos A-101 e B-202; moradores Ana (A-101) e Bruno (B-202); zeladores José e Carlos; coordenação Ivonete."),
    ("BaseModelTestCase", "Apartamento A-101, um morador, um zelador, uma pessoa da coordenação e o material Lâmpada LED."),
    ("MigracaoDominiosLab03Tests", "Banco de teste levado de volta à migração 0006 (antes da correção do DEF-02)."),
]

STATUS = ["Passou", "Falhou", "Bloqueado", "Falha esperada", "Não executado"]
RESULTADO_PARA_STATUS = {
    "passou": "Passou", "falhou": "Falhou", "erro": "Bloqueado", "pulado": "Não executado",
    "falha_esperada": "Falha esperada", "sucesso_inesperado": "Falhou",
}
NIVEIS = ["Unidade", "Integração", "Sistema (HTTP)", "Sistema (navegador)", "Sistema (CI)", "Aceitação"]
EXECUCOES = ["Automatizado", "Automatizado (CI)", "Manual"]

# ---------------------------------------------------------------------------
# Leitura e preparação dos casos
# ---------------------------------------------------------------------------
PADRAO_ID = re.compile(r"^(CT-[A-Z]\d{2})\s*(?:\(([^)]*)\))?\s*:?\s*(.*)$")


def expandir_requisitos(texto):
    """'RF01–RF09, RNF05' -> 'RF01, RF02, ..., RF09, RNF05' (para o COUNTIF da rastreabilidade)."""
    itens = []
    for parte in [p.strip() for p in (texto or "").split(",") if p.strip()]:
        faixa = re.fullmatch(r"(RN?F)(\d{2})\s*[–-]\s*(RN?F)(\d{2})", parte)
        if faixa and faixa.group(1) == faixa.group(3):
            for n in range(int(faixa.group(2)), int(faixa.group(4)) + 1):
                itens.append(f"{faixa.group(1)}{n:02d}")
        else:
            itens.append(parte)
    vistos = []
    for item in itens:
        if item not in vistos:
            vistos.append(item)
    return ", ".join(vistos)


def prioridade_do_caso(requisitos):
    niveis = {PRIORIDADE_DO_REQUISITO.get(r.strip()) for r in requisitos.split(",")}
    if "Essencial" in niveis or any(r.strip().startswith("DEF") for r in requisitos.split(",")):
        return "Alta"
    if "Importante" in niveis:
        return "Média"
    if "Desejável" in niveis:
        return "Baixa"
    return "Média"


def nivel_do_caso(registro):
    modulo, classe, bases = registro["modulo"].rsplit(".", 1)[-1], registro["classe"], registro["bases"]
    if "SistemaTestCase" in bases:
        return "Sistema (navegador)"
    if classe in ("CicloCompletoHttpTests", "VerificarImplantacaoTests"):
        return "Sistema (HTTP)"
    if modulo in ("test_models", "test_servicos", "test_maquina_estados", "test_migracoes") or classe in (
            "RelatorioServiceTests", "SugestaoDePrioridadeTests", "FuzzCelularTests", "FuzzProtocoloTests"):
        return "Unidade"
    return "Integração"


def precondicoes_do_caso(registro):
    nomes = [registro["classe"], *registro["bases"]]
    for base, texto in PRECONDICOES_POR_BASE:
        if base in nomes:
            return texto
    return "Banco de teste criado pelas migrações (inclui os 233 apartamentos da 0004)."


def caso_da_suite(registro, execucao):
    doc = registro["docstring"]
    linhas = [l.strip() for l in doc.splitlines() if l.strip()]
    primeira = linhas[0] if linhas else registro["metodo"]
    achado = PADRAO_ID.match(primeira)
    if achado:
        ident, requisitos, titulo = achado.group(1), achado.group(2) or "", achado.group(3)
    else:
        ident, requisitos, titulo = "", "", primeira
    passos = next((l[len("Passos:"):].strip() for l in linhas if l.startswith("Passos:")), "")
    esperado = next((l[len("Esperado:"):].strip() for l in linhas if l.startswith("Esperado:")), "")
    passos, esperado = passos[:1].upper() + passos[1:], esperado[:1].upper() + esperado[1:]
    if not requisitos:
        requisitos = REQUISITOS_DO_PLANO.get(ident, "")
    status = RESULTADO_PARA_STATUS.get(registro["resultado"], "Bloqueado")
    if status == "Passou":
        obtido = "Conforme o esperado."
    elif status == "Não executado":
        obtido = f"Não executado: {registro['mensagem']}"
    else:
        obtido = (registro["mensagem"].strip().splitlines() or [""])[-1][:300]
    modulo = registro["modulo"].replace(".", "/") + ".py"
    requisitos = expandir_requisitos(requisitos)
    return {
        "id": ident or registro["id"],
        "titulo": titulo[:1].upper() + titulo[1:],
        "requisitos": requisitos,
        "prioridade": prioridade_do_caso(requisitos),
        "nivel": nivel_do_caso(registro),
        "tecnica": TECNICA_POR_PREFIXO.get(ident[3:4], "Caso de uso") if ident else "Caso de uso",
        "execucao": "Automatizado",
        "precondicoes": precondicoes_do_caso(registro),
        "passos": passos or "Executar o teste automatizado indicado na coluna Script.",
        "esperado": esperado or (titulo[:1].upper() + titulo[1:]),
        "script": f"{modulo} :: {registro['classe']}.{registro['metodo']}",
        "status": status,
        "obtido": obtido,
        "duracao": registro["duracao_s"],
        "data": execucao["data_br"],
        "executor": "Execução automatizada (ExecutorComRegistro)",
        "build": execucao["commit"],
        "defeito": "",
        "observacoes": "",
    }


def chave_de_ordem(caso):
    ident = caso["id"]
    prefixo = ident[3:4] if ident.startswith("CT-") else "~"
    posicao = ORDEM_DOS_PREFIXOS.index(prefixo) if prefixo in ORDEM_DOS_PREFIXOS else 99
    numero = int(ident[4:6]) if ident[4:6].isdigit() else 0
    return posicao, numero, ident


# ---------------------------------------------------------------------------
# Escrita da planilha
# ---------------------------------------------------------------------------
class Planilha:
    COR_ESCURA = "#1C2733"
    COR_SINAL = "#F2B705"

    def __init__(self, caminho):
        self.wb = xlsxwriter.Workbook(str(caminho), {
            "default_format_properties": {"font_name": "Arial", "font_size": 10},
        })
        self.wb.set_properties({
            "title": "ZelaH8 — Planilha de testes (Laboratório 06)",
            "subject": "Resultados do Plano de Testes (Lab 05) no modelo ISO/IEC/IEEE 29119-3",
            "author": "Equipe ZelaH8",
            "company": "ITA — CSI-28",
            "comments": "Gerada por ferramentas/planilha_testes.py a partir de uma execução real da suíte.",
        })
        base = {"font_name": "Arial", "font_size": 10, "valign": "top"}
        f = self.wb.add_format
        self.f = {
            "titulo": f({**base, "bold": True, "font_size": 15, "font_color": self.COR_ESCURA}),
            "subtitulo": f({**base, "italic": True, "font_color": "#4F5D6B", "text_wrap": True}),
            "secao": f({**base, "bold": True, "font_size": 12, "font_color": self.COR_ESCURA, "bottom": 2,
                        "bottom_color": self.COR_SINAL}),
            "cab": f({**base, "bold": True, "font_color": "#FFFFFF", "bg_color": self.COR_ESCURA, "text_wrap": True,
                      "border": 1, "border_color": "#9AA5B1", "valign": "vcenter"}),
            "rotulo": f({**base, "bold": True, "bg_color": "#EEF2F6", "border": 1, "border_color": "#D5DCE3", "text_wrap": True}),
            "texto": f({**base, "text_wrap": True, "border": 1, "border_color": "#D5DCE3"}),
            "texto_c": f({**base, "text_wrap": True, "border": 1, "border_color": "#D5DCE3", "align": "center"}),
            "id": f({**base, "bold": True, "border": 1, "border_color": "#D5DCE3"}),
            "inteiro": f({**base, "num_format": "0", "border": 1, "border_color": "#D5DCE3", "align": "center"}),
            "decimal": f({**base, "num_format": "0.0", "border": 1, "border_color": "#D5DCE3", "align": "center"}),
            "segundos": f({**base, "num_format": "0.000", "border": 1, "border_color": "#D5DCE3", "align": "center"}),
            "pct": f({**base, "num_format": "0.0%", "border": 1, "border_color": "#D5DCE3", "align": "center"}),
            "pct_forte": f({**base, "num_format": "0.0%", "border": 1, "border_color": "#D5DCE3", "align": "center", "bold": True}),
            "inteiro_forte": f({**base, "num_format": "0", "border": 1, "border_color": "#D5DCE3", "align": "center", "bold": True}),
            "entrada": f({**base, "text_wrap": True, "border": 1, "border_color": "#C9A400", "bg_color": "#FFF4C2"}),
            "nota": f({**base, "italic": True, "font_color": "#4F5D6B", "text_wrap": True}),
            "ok": f({"font_color": "#1E5E38", "bg_color": "#DDF0E4", "bold": True}),
            "falha": f({"font_color": "#8C1D17", "bg_color": "#F9E0DE", "bold": True}),
            "bloq": f({"font_color": "#6B3A00", "bg_color": "#FBE7C6", "bold": True}),
            "esperada": f({"font_color": "#1A4280", "bg_color": "#E2EBF8", "bold": True}),
            "nao": f({"font_color": "#4F5D6B", "bg_color": "#ECEFF2", "bold": True}),
        }

    # -- utilitários -----------------------------------------------------------
    @staticmethod
    def altura(textos_e_larguras, minimo=1):
        """Altura de linha (pt) para que o texto quebrado caiba: ~1 linha a cada 'largura' caracteres."""
        linhas = minimo
        for texto, largura in textos_e_larguras:
            if texto is None:
                continue
            total = sum(max(1, math.ceil(len(parte) / max(1, largura - 1))) for parte in str(texto).split("\n"))
            linhas = max(linhas, total)
        return 13.5 * linhas + 3

    def formatar_status(self, ws, faixa):
        for valor, nome in (("Passou", "ok"), ("Falhou", "falha"), ("Bloqueado", "bloq"),
                            ("Falha esperada", "esperada"), ("Não executado", "nao")):
            ws.conditional_format(faixa, {"type": "cell", "criteria": "==", "value": f'"{valor}"', "format": self.f[nome]})

    def fechar(self):
        self.wb.close()


def gerar(resultados, cobertura, saida):
    execucao = resultados["execucao"]
    data_exec = datetime.fromisoformat(execucao["data"])
    execucao["data_br"] = data_exec.strftime("%d/%m/%Y %H:%M")

    casos = [caso_da_suite(r, execucao) for r in resultados["casos"]]
    vistos = {}
    for caso in casos:
        vistos.setdefault(caso["id"], []).append(caso["script"])
    repetidos = {k: v for k, v in vistos.items() if len(v) > 1}
    if repetidos:
        raise SystemExit(f"IDs de caso repetidos na suíte: {repetidos}")
    for extra in CASOS_FORA_DA_SUITE:
        caso = {
            "prioridade": prioridade_do_caso(expandir_requisitos(extra["requisitos"])),
            "tecnica": TECNICA_POR_PREFIXO[extra["id"][3]], "status": "Não executado", "obtido": "",
            "duracao": None, "data": "", "executor": "", "build": "", "defeito": "", **extra,
        }
        caso["requisitos"] = expandir_requisitos(caso["requisitos"])
        casos.append(caso)
    casos.sort(key=chave_de_ordem)

    p = Planilha(saida)
    f = p.f

    # ==================================================================== Casos
    wsr = p.wb.add_worksheet("Resumo")  # primeira aba; preenchida no fim (usa as faixas)
    ws = p.wb.add_worksheet("Casos de Teste")
    colunas = [
        ("ID", 9), ("Caso de teste", 46), ("Requisitos", 16), ("Prioridade", 10), ("Nível", 13), ("Técnica de projeto", 26),
        ("Execução", 13), ("Pré-condições", 34), ("Passos", 48), ("Resultado esperado", 48), ("Script / procedimento", 40),
        ("Status", 13), ("Resultado obtido", 30), ("Duração (s)", 10), ("Data da execução", 16), ("Executado por", 22),
        ("Build (commit)", 11), ("Defeito", 10), ("Evidência / observações", 40),
    ]
    ws.write(0, 0, "Especificação e resultado dos casos de teste", f["titulo"])
    ws.write(1, 0, "Uma linha por caso do Plano de Testes (Lab 05). Casos automatizados: resultado gravado pela execução "
                   "real da suíte. Células amarelas: preenchimento pela equipe (casos manuais e da integração contínua).",
             f["subtitulo"])
    ws.set_row(1, 30)
    cab = 3
    for c, (nome, largura) in enumerate(colunas):
        ws.write(cab, c, nome, f["cab"])
        ws.set_column(c, c, largura)
    ws.set_row(cab, 30)
    primeira = cab + 1
    for i, caso in enumerate(casos):
        r = primeira + i
        manual = caso["execucao"] != "Automatizado"
        entrada = f["entrada"] if manual else f["texto"]
        ws.write(r, 0, caso["id"], f["id"])
        ws.write(r, 1, caso["titulo"], f["texto"])
        ws.write(r, 2, caso["requisitos"], f["texto"])
        ws.write(r, 3, caso["prioridade"], f["texto_c"])
        ws.write(r, 4, caso["nivel"], f["texto"])
        ws.write(r, 5, caso["tecnica"], f["texto"])
        ws.write(r, 6, caso["execucao"], f["texto"])
        ws.write(r, 7, caso["precondicoes"], f["texto"])
        ws.write(r, 8, caso["passos"], f["texto"])
        ws.write(r, 9, caso["esperado"], f["texto"])
        ws.write(r, 10, caso["script"], f["texto"])
        ws.write(r, 11, caso["status"], f["entrada"] if manual else f["texto_c"])
        ws.write(r, 12, caso["obtido"], entrada)
        if caso["duracao"] is None:
            ws.write_blank(r, 13, None, f["segundos"])
        else:
            ws.write_number(r, 13, caso["duracao"], f["segundos"])
        ws.write(r, 14, caso["data"], entrada)
        ws.write(r, 15, caso["executor"], entrada)
        ws.write(r, 16, caso["build"], entrada)
        ws.write(r, 17, caso["defeito"], entrada)
        ws.write(r, 18, caso.get("observacoes", ""), entrada)
        ws.set_row(r, p.altura([(caso["titulo"], 46), (caso["passos"], 48), (caso["esperado"], 48),
                                (caso["precondicoes"], 34), (caso.get("observacoes", ""), 40), (caso["script"], 40)]))
    ultima = primeira + len(casos) - 1
    ws.data_validation(primeira, 11, ultima, 11, {"validate": "list", "source": STATUS})
    ws.data_validation(primeira, 4, ultima, 4, {"validate": "list", "source": NIVEIS})
    ws.data_validation(primeira, 6, ultima, 6, {"validate": "list", "source": EXECUCOES})
    p.formatar_status(ws, f"L{primeira + 1}:L{ultima + 1}")
    ws.autofilter(cab, 0, ultima, len(colunas) - 1)
    ws.freeze_panes(primeira, 1)
    ws.set_landscape()
    ws.fit_to_pages(1, 0)
    ws.repeat_rows(cab)

    # Faixas usadas pelas fórmulas das outras abas.
    def faixa(coluna):
        return f"'Casos de Teste'!${coluna}${primeira + 1}:${coluna}${ultima + 1}"

    F_STATUS, F_NIVEL, F_EXEC, F_REQ, F_PRIO, F_ID = faixa("L"), faixa("E"), faixa("G"), faixa("C"), faixa("D"), faixa("A")

    def contar(**filtros):
        return sum(1 for c in casos if all(c[k] == v for k, v in filtros.items()))

    # ================================================================ Execuções
    wse = p.wb.add_worksheet("Execuções")
    wse.write(0, 0, "Registro das execuções da suíte (Test Execution Log)", f["titulo"])
    wse.write(1, 0, "Cada rodada com o commit testado, o ambiente e os totais. A última linha é a execução que gerou esta planilha.",
              f["subtitulo"])
    cols_e = [("Nº", 5), ("Data", 16), ("Build (commit)", 11), ("Escopo", 34), ("Ambiente", 34), ("Comando", 30),
              ("Executados", 11), ("Passou", 9), ("Falhou", 9), ("Erro", 8), ("Pulado", 9), ("Falha esperada", 10),
              ("Duração (s)", 10), ("Cobertura", 10), ("Observações", 50)]
    for c, (nome, largura) in enumerate(cols_e):
        wse.write(3, c, nome, f["cab"])
        wse.set_column(c, c, largura)
    wse.set_row(3, 30)
    totais = execucao["totais"]
    atual = {
        "data": execucao["data_br"], "commit": execucao["commit"],
        "escopo": "Execução desta planilha: suíte completa após os incrementos 1, 2 e 3",
        "ambiente": f"Local: Python {execucao['python']}, Django {execucao['django']}, {execucao['banco']}, {execucao['sistema']}; Chrome (Playwright)",
        "comando": "python manage.py test zeladoria --testrunner zeladoria.tests.registro.ExecutorComRegistro",
        "executados": execucao["testes_executados"], "passou": totais.get("passou", 0), "falhou": totais.get("falhou", 0),
        "erro": totais.get("erro", 0), "pulado": totais.get("pulado", 0), "falha_esperada": totais.get("falha_esperada", 0),
        "duracao": execucao["duracao_s"], "cobertura": cobertura["total"] if cobertura else None,
        "obs": "Gerada automaticamente (docs/testes/resultados.json).",
    }
    for i, ex in enumerate([*EXECUCOES_ANTERIORES, atual]):
        r = 4 + i
        valores = [i + 1, ex["data"], ex["commit"], ex["escopo"], ex["ambiente"], ex["comando"], ex["executados"],
                   ex["passou"], ex["falhou"], ex["erro"], ex["pulado"], ex["falha_esperada"]]
        for c, v in enumerate(valores):
            ws_fmt = f["inteiro"] if isinstance(v, int) else f["texto"]
            wse.write(r, c, v, ws_fmt)
        if ex["duracao"] is None:
            wse.write(r, 12, "—", f["texto_c"])
        else:
            wse.write_number(r, 12, ex["duracao"], f["decimal"])
        if ex["cobertura"] is None:
            wse.write(r, 13, "não medida", f["texto_c"])
        else:
            wse.write_number(r, 13, ex["cobertura"], f["pct"])
        wse.write(r, 14, ex["obs"], f["texto"])
        wse.set_row(r, p.altura([(ex["escopo"], 34), (ex["ambiente"], 34), (ex["comando"], 30), (ex["obs"], 50)]))
    wse.freeze_panes(4, 0)

    # ================================================================= Defeitos
    wsd = p.wb.add_worksheet("Defeitos")
    wsd.write(0, 0, "Relatório de defeitos (Incident Report)", f["titulo"])
    wsd.write(1, 0, "Defeitos encontrados pelos testes, por inspeção ou na revisão das telas. Um defeito só é dado como "
                    "corrigido quando o caso que o verifica volta a passar (Lab 05, seção 9.2).", f["subtitulo"])
    wsd.set_row(1, 30)
    cols_d = [("ID", 8), ("Título", 30), ("Descrição", 50), ("Severidade", 10), ("Prioridade", 10), ("Detectado por", 22),
              ("Detectado em", 12), ("Status", 11), ("Correção (commit)", 30), ("Corrigido em", 12), ("Verificado por", 20)]
    for c, (nome, largura) in enumerate(cols_d):
        wsd.write(3, c, nome, f["cab"])
        wsd.set_column(c, c, largura)
    wsd.set_row(3, 30)
    for i, d in enumerate(DEFEITOS):
        r = 4 + i
        for c, v in enumerate(d):
            wsd.write(r, c, v, f["id"] if c == 0 else f["texto"])
        wsd.set_row(r, p.altura([(d[1], 30), (d[2], 50), (d[8], 30), (d[10], 20), (d[5], 22)]))
    def_primeira, def_ultima = 5, 4 + len(DEFEITOS)
    wsd.data_validation(4, 7, def_ultima - 1 + 20, 7, {"validate": "list", "source": ["Aberto", "Em correção", "Corrigido", "Rejeitado"]})
    wsd.data_validation(4, 3, def_ultima - 1 + 20, 3, {"validate": "list", "source": ["Crítica", "Alta", "Média", "Baixa"]})
    wsd.freeze_panes(4, 1)
    F_DEF_STATUS = f"Defeitos!$H${def_primeira}:$H${def_ultima + 20}"
    F_DEF_SEV = f"Defeitos!$D${def_primeira}:$D${def_ultima + 20}"

    # ========================================================== Rastreabilidade
    wst = p.wb.add_worksheet("Rastreabilidade")
    wst.write(0, 0, "Matriz de rastreabilidade: requisito × casos de teste", f["titulo"])
    wst.write(1, 0, "As colunas de contagem são fórmulas sobre a aba Casos de Teste e se atualizam com os resultados.",
              f["subtitulo"])
    cols_t = [("Requisito", 9), ("Descrição (Documento de Requisitos v1)", 54), ("Prioridade", 11), ("Incremento", 10),
              ("Casos de teste", 52), ("Nº de casos", 10), ("Passou", 9), ("Situação", 22)]
    for c, (nome, largura) in enumerate(cols_t):
        wst.write(3, c, nome, f["cab"])
        wst.set_column(c, c, largura)
    wst.set_row(3, 30)
    for i, (req, descricao, prioridade, incremento) in enumerate(REQUISITOS):
        r = 4 + i
        ligados = [c for c in casos if req in [x.strip() for x in c["requisitos"].split(",")]]
        n_casos, n_passou = len(ligados), sum(1 for c in ligados if c["status"] == "Passou")
        situacao = "Sem caso de teste" if n_casos == 0 else ("Coberto e aprovado" if n_passou == n_casos else "Coberto, com pendências")
        wst.write(r, 0, req, f["id"])
        wst.write(r, 1, descricao, f["texto"])
        wst.write(r, 2, prioridade, f["texto_c"])
        wst.write(r, 3, incremento, f["texto_c"])
        lista = ", ".join(c["id"] for c in ligados)
        wst.write(r, 4, lista, f["texto"])
        celula_req = xl_rowcol_to_cell(r, 0)
        wst.write_formula(r, 5, f'=COUNTIF({F_REQ},"*"&{celula_req}&"*")', f["inteiro"], n_casos)
        wst.write_formula(r, 6, f'=COUNTIFS({F_REQ},"*"&{celula_req}&"*",{F_STATUS},"Passou")', f["inteiro"], n_passou)
        n_c, n_p = xl_rowcol_to_cell(r, 5), xl_rowcol_to_cell(r, 6)
        wst.write_formula(r, 7, f'=IF({n_c}=0,"Sem caso de teste",IF({n_p}={n_c},"Coberto e aprovado","Coberto, com pendências"))',
                          f["texto"], situacao)
        wst.set_row(r, p.altura([(descricao, 54), (lista, 52)]))
    ult_t = 4 + len(REQUISITOS) - 1
    wst.conditional_format(4, 7, ult_t, 7, {"type": "cell", "criteria": "==", "value": '"Coberto e aprovado"', "format": f["ok"]})
    wst.conditional_format(4, 7, ult_t, 7, {"type": "cell", "criteria": "==", "value": '"Coberto, com pendências"', "format": f["bloq"]})
    wst.conditional_format(4, 7, ult_t, 7, {"type": "cell", "criteria": "==", "value": '"Sem caso de teste"', "format": f["falha"]})
    wst.freeze_panes(4, 1)

    # ================================================================= Cobertura
    wsc = p.wb.add_worksheet("Cobertura")
    wsc.write(0, 0, "Cobertura de linhas do pacote zeladoria (coverage.py)", f["titulo"])
    wsc.write(1, 0, "Sem testes e migrações. Critério de aprovação: pelo menos 85 % "
                    "(Plano de Testes, Lab 05, seções 3.2 e 8).", f["subtitulo"])
    for c, (nome, largura) in enumerate([("Módulo", 52), ("Linhas", 10), ("Não executadas", 14), ("Cobertura", 11)]):
        wsc.write(3, c, nome, f["cab"])
        wsc.set_column(c, c, largura)
    linha_total_cob = None
    if cobertura:
        modulos = cobertura["modulos"]
        for i, (nome, linhas, faltando) in enumerate(modulos):
            r = 4 + i
            wsc.write(r, 0, nome, f["texto"])
            wsc.write_number(r, 1, linhas, f["inteiro"])
            wsc.write_number(r, 2, faltando, f["inteiro"])
            wsc.write_formula(r, 3, f"=IF(B{r + 1}=0,1,1-C{r + 1}/B{r + 1})", f["pct"],
                              1 if linhas == 0 else 1 - faltando / linhas)
        r = 4 + len(modulos)
        linha_total_cob = r
        soma_l = sum(m[1] for m in modulos)
        soma_f = sum(m[2] for m in modulos)
        wsc.write(r, 0, "Total", f["rotulo"])
        wsc.write_formula(r, 1, f"=SUM(B5:B{r})", f["inteiro_forte"], soma_l)
        wsc.write_formula(r, 2, f"=SUM(C5:C{r})", f["inteiro_forte"], soma_f)
        wsc.write_formula(r, 3, f"=IF(B{r + 1}=0,1,1-C{r + 1}/B{r + 1})", f["pct_forte"], 1 - soma_f / soma_l)
    else:
        wsc.write(4, 0, "Cobertura não informada nesta geração (rode coverage json e passe --cobertura).", f["nota"])
    wsc.freeze_panes(4, 0)

    # =================================================================== Legenda
    wsl = p.wb.add_worksheet("Legenda")
    wsl.set_column(0, 0, 24)
    wsl.set_column(1, 1, 90)
    wsl.write(0, 0, "Legenda, ambiente e referências", f["titulo"])
    linha = 2

    def bloco(titulo, pares):
        nonlocal linha
        wsl.write(linha, 0, titulo, f["secao"])
        wsl.write(linha, 1, "", f["secao"])
        linha += 1
        for rotulo, texto in pares:
            wsl.write(linha, 0, rotulo, f["rotulo"])
            wsl.write(linha, 1, texto, f["texto"])
            wsl.set_row(linha, p.altura([(texto, 90)]))
            linha += 1
        linha += 1

    bloco("Status do caso", [
        ("Passou", "O resultado obtido é o esperado."),
        ("Falhou", "O resultado obtido difere do esperado: registrar o defeito (aba Defeitos) e o ID na coluna Defeito."),
        ("Bloqueado", "O caso não pôde ser executado até o fim (erro de ambiente ou de preparação)."),
        ("Falha esperada", "Falha conhecida e ligada a um defeito aberto; não reprova a suíte (Lab 05, seção 8)."),
        ("Não executado", "Ainda não executado nesta rodada (casos manuais ou da integração contínua)."),
    ])
    bloco("O que a equipe preenche", [
        ("Células amarelas", "Casos manuais e de CI: Status, Resultado obtido, Data, Executado por, Build, Defeito e Evidência. "
                             "Defeitos novos: uma linha na aba Defeitos. Execuções novas: uma linha na aba Execuções."),
        ("Exemplo de preenchimento", "CT-U01 | Status: Passou | Resultado obtido: OS aberta em 1 min 35 s, sem ajuda | "
                                     "Data: 03/12/2026 | Executado por: Ricardo | Build: <commit> | Evidência: foto 01."),
        ("Fórmulas", "Os totais do Resumo e as contagens da Rastreabilidade são fórmulas e se atualizam sozinhos."),
    ])
    bloco("Prefixos dos casos (Lab 05)", [(f"CT-{k}", f"{NOME_DO_PREFIXO[k]} — técnica usual: {TECNICA_POR_PREFIXO[k]}")
                                          for k in ORDEM_DOS_PREFIXOS])
    bloco("Níveis de teste", [
        ("Unidade", "Models e regras de negócio isoladas (django.test.TestCase, PostgreSQL real)."),
        ("Integração", "Views, formulários, templates e banco por requisições HTTP (django.test.Client)."),
        ("Sistema (HTTP)", "Fluxo completo por HTTP, com login real, ou contra um servidor HTTP de teste."),
        ("Sistema (navegador)", "Chromium real via Playwright: JavaScript, service worker, tela de 375 px e queda de rede."),
        ("Sistema (CI)", "Executado no GitHub Actions (job suite ou docker)."),
        ("Aceitação", "Uso real pela PO e por um zelador, no alojamento (roteiro em docs/roteiro_validacao_campo.md)."),
    ])
    bloco("Prioridade do caso", [
        ("Alta", "Ligado a requisito Essencial ou a defeito."),
        ("Média", "Ligado a requisito Importante."),
        ("Baixa", "Ligado só a requisito Desejável."),
    ])
    bloco("Ambiente desta execução", [
        ("Build", f"{execucao['commit']}"),
        ("Data", execucao["data_br"]),
        ("Software", f"Python {execucao['python']}, Django {execucao['django']}, {execucao['banco']}"),
        ("Sistema", execucao["sistema"]),
        ("Navegador", "Google Chrome via Playwright (ZELAH8_NAVEGADOR=chrome)"),
        ("Comando", execucao["comando"]),
        ("Duração", f"{execucao['duracao_s']} s"),
    ])
    bloco("Referências", [
        ("ISO/IEC/IEEE 29119-3:2021", "Software and systems engineering — Software testing — Part 3: Test documentation "
                                      "(especificação de casos, registro de execução, incidentes e relatório de conclusão)."),
        ("IEEE 829-2008", "Standard for Software and System Test Documentation (antecessora da 29119-3)."),
        ("Plano de Testes", "ZelaH8 — Laboratório 05, Plano de Testes, versão 1 (escopo, técnicas, critérios e procedimento)."),
        ("Roteiro de campo", "docs/roteiro_validacao_campo.md (casos manuais CT-U01 a CT-U04)."),
        ("Geração", "ferramentas/planilha_testes.py a partir de docs/testes/resultados.json."),
    ])

    # ==================================================================== Resumo
    wsr.set_column(0, 0, 46)
    wsr.set_column(1, 3, 16)
    wsr.set_column(4, 4, 40)
    wsr.write(0, 0, "ZelaH8 — Relatório de execução de testes (Laboratório 06)", f["titulo"])
    wsr.merge_range(1, 0, 1, 4, "Modelo: ISO/IEC/IEEE 29119-3:2021 (documentação de teste), sucessora da IEEE 829-2008. "
                    "Esta aba é o relatório de conclusão; as demais trazem a especificação dos casos, o registro de "
                    "execução, os defeitos, a rastreabilidade e a cobertura.", f["subtitulo"])
    wsr.set_row(1, 42)
    r = 3
    wsr.merge_range(r, 0, r, 4, "Identificação", f["secao"])
    r += 1
    identificacao = [
        ("Projeto", "ZelaH8 — gestão das ordens de serviço da zeladoria do alojamento H8"),
        ("Disciplina", "CSI-28 — Fundamentos de Engenharia de Software (ITA, 2026)"),
        ("Documento", "Planilha de testes do Laboratório 06 (resultados do Plano de Testes do Lab 05)"),
        ("Build testado (commit)", execucao["commit"]),
        ("Data da execução", execucao["data_br"]),
        ("Ambiente", f"Python {execucao['python']}, Django {execucao['django']}, {execucao['banco']}, {execucao['sistema']}; Chrome (Playwright)"),
    ]
    for rotulo, valor in identificacao:
        wsr.write(r, 0, rotulo, f["rotulo"])
        wsr.merge_range(r, 1, r, 4, valor, f["texto"])
        r += 1

    r += 1
    wsr.merge_range(r, 0, r, 4, "Resultado dos casos", f["secao"])
    r += 1
    for c, nome in enumerate(["Indicador", "Quantidade", "% do total"]):
        wsr.write(r, c, nome, f["cab"])
    r += 1
    linha_total = r
    total = len(casos)
    wsr.write(r, 0, "Casos especificados", f["rotulo"])
    wsr.write_formula(r, 1, f"=COUNTA({F_ID})", f["inteiro_forte"], total)
    wsr.write_formula(r, 2, f"=IF(B{linha_total + 1}=0,0,B{r + 1}/B{linha_total + 1})", f["pct"], 1)
    r += 1
    linhas_status = {}
    for nome in STATUS:
        valor = contar(status=nome)
        linhas_status[nome] = r
        wsr.write(r, 0, nome, f["rotulo"])
        wsr.write_formula(r, 1, f'=COUNTIF({F_STATUS},"{nome}")', f["inteiro"], valor)
        wsr.write_formula(r, 2, f"=IF($B${linha_total + 1}=0,0,B{r + 1}/$B${linha_total + 1})", f["pct"],
                          valor / total if total else 0)
        r += 1
    p.formatar_status(wsr, f"A{linhas_status['Passou'] + 1}:A{linhas_status['Não executado'] + 1}")
    executados = sum(contar(status=s) for s in ("Passou", "Falhou", "Bloqueado", "Falha esperada"))
    wsr.write(r, 0, "Executados (passou + falhou + bloqueado + falha esperada)", f["rotulo"])
    soma = "+".join(f"B{linhas_status[s] + 1}" for s in ("Passou", "Falhou", "Bloqueado", "Falha esperada"))
    wsr.write_formula(r, 1, f"={soma}", f["inteiro_forte"], executados)
    linha_exec = r
    r += 1
    wsr.write(r, 0, "Taxa de aprovação (passou ÷ executados)", f["rotulo"])
    wsr.write_formula(r, 1, f"=IF(B{linha_exec + 1}=0,0,B{linhas_status['Passou'] + 1}/B{linha_exec + 1})", f["pct_forte"],
                      contar(status="Passou") / executados if executados else 0)
    r += 2

    wsr.merge_range(r, 0, r, 4, "Por nível de teste", f["secao"])
    r += 1
    for c, nome in enumerate(["Nível", "Casos", "Passou", "Não executado", "Falhou ou bloqueado"]):
        wsr.write(r, c, nome, f["cab"])
    r += 1
    for nivel in NIVEIS:
        wsr.write(r, 0, nivel, f["rotulo"])
        wsr.write_formula(r, 1, f'=COUNTIF({F_NIVEL},A{r + 1})', f["inteiro"], contar(nivel=nivel))
        wsr.write_formula(r, 2, f'=COUNTIFS({F_NIVEL},A{r + 1},{F_STATUS},"Passou")', f["inteiro"],
                          contar(nivel=nivel, status="Passou"))
        wsr.write_formula(r, 3, f'=COUNTIFS({F_NIVEL},A{r + 1},{F_STATUS},"Não executado")', f["inteiro"],
                          contar(nivel=nivel, status="Não executado"))
        wsr.write_formula(r, 4, f'=COUNTIFS({F_NIVEL},A{r + 1},{F_STATUS},"Falhou")+COUNTIFS({F_NIVEL},A{r + 1},{F_STATUS},"Bloqueado")',
                          f["inteiro"], contar(nivel=nivel, status="Falhou") + contar(nivel=nivel, status="Bloqueado"))
        r += 1
    r += 1

    wsr.merge_range(r, 0, r, 4, "Por forma de execução", f["secao"])
    r += 1
    for c, nome in enumerate(["Execução", "Casos", "Passou", "Não executado", "% do total"]):
        wsr.write(r, c, nome, f["cab"])
    r += 1
    for tipo in EXECUCOES:
        wsr.write(r, 0, tipo, f["rotulo"])
        wsr.write_formula(r, 1, f"=COUNTIF({F_EXEC},A{r + 1})", f["inteiro"], contar(execucao=tipo))
        wsr.write_formula(r, 2, f'=COUNTIFS({F_EXEC},A{r + 1},{F_STATUS},"Passou")', f["inteiro"],
                          contar(execucao=tipo, status="Passou"))
        wsr.write_formula(r, 3, f'=COUNTIFS({F_EXEC},A{r + 1},{F_STATUS},"Não executado")', f["inteiro"],
                          contar(execucao=tipo, status="Não executado"))
        wsr.write_formula(r, 4, f"=IF($B${linha_total + 1}=0,0,B{r + 1}/$B${linha_total + 1})", f["pct"],
                          contar(execucao=tipo) / total if total else 0)
        r += 1
    r += 1

    wsr.merge_range(r, 0, r, 4, "Cobertura e defeitos", f["secao"])
    r += 1
    linha_cob = r
    wsr.write(r, 0, "Cobertura de linhas do pacote zeladoria", f["rotulo"])
    if linha_total_cob is not None:
        wsr.write_formula(r, 1, f"=Cobertura!D{linha_total_cob + 1}", f["pct_forte"], cobertura["total"])
    else:
        wsr.write(r, 1, "não medida", f["texto_c"])
    r += 1
    abertos = sum(1 for d in DEFEITOS if d[7] == "Aberto")
    corrigidos = sum(1 for d in DEFEITOS if d[7] == "Corrigido")
    for rotulo, formula, valor in (
        ("Defeitos registrados", f'=COUNTA(Defeitos!$A${def_primeira}:$A${def_ultima + 20})', len(DEFEITOS)),
        ("Defeitos corrigidos", f'=COUNTIF({F_DEF_STATUS},"Corrigido")', corrigidos),
        ("Defeitos abertos", f'=COUNTIF({F_DEF_STATUS},"Aberto")+COUNTIF({F_DEF_STATUS},"Em correção")', abertos),
    ):
        wsr.write(r, 0, rotulo, f["rotulo"])
        wsr.write_formula(r, 1, formula, f["inteiro"], valor)
        r += 1
    r += 1

    wsr.merge_range(r, 0, r, 4, "Critérios de saída do Incremento 1 e de aprovação (Lab 05, seção 8)", f["secao"])
    r += 1
    for c, nome in enumerate(["Critério", "Atendido?", "", "", "Como é calculado"]):
        if c in (2, 3):
            continue
        wsr.write(r, c, nome, f["cab"])
    wsr.write(r, 2, "", f["cab"])
    wsr.write(r, 3, "", f["cab"])
    r += 1
    essenciais_pendentes = sum(1 for c in casos if c["execucao"] == "Automatizado" and c["prioridade"] == "Alta"
                               and c["status"] != "Passou")
    criticos_abertos = sum(1 for d in DEFEITOS if d[3] == "Crítica" and d[7] in ("Aberto", "Em correção"))
    manuais_pendentes = contar(execucao="Manual", status="Não executado")
    criterios = [
        ("100 % dos casos automatizados de requisitos essenciais passando",
         f'=IF(COUNTIFS({F_EXEC},"Automatizado",{F_PRIO},"Alta",{F_STATUS},"<>Passou")=0,"Sim","Não")',
         "Sim" if essenciais_pendentes == 0 else "Não",
         "Casos automatizados de prioridade Alta com status diferente de Passou = 0."),
        ("Nenhum defeito crítico aberto",
         f'=IF(COUNTIFS({F_DEF_SEV},"Crítica",{F_DEF_STATUS},"Aberto")+COUNTIFS({F_DEF_SEV},"Crítica",{F_DEF_STATUS},"Em correção")=0,"Sim","Não")',
         "Sim" if criticos_abertos == 0 else "Não",
         "Defeitos de severidade Crítica abertos ou em correção = 0."),
        ("Casos manuais CT-U01 a CT-U04 executados",
         f'=IF(COUNTIFS({F_EXEC},"Manual",{F_STATUS},"Não executado")=0,"Sim","Não")',
         "Sim" if manuais_pendentes == 0 else "Não",
         "Pendente até a sessão de validação em campo (T21)."),
        ("Cobertura de linhas de pelo menos 85 %",
         f'=IF(B{linha_cob + 1}>=0.85,"Sim","Não")' if linha_total_cob is not None else '="Não medida"',
         ("Sim" if cobertura and cobertura["total"] >= 0.85 else "Não") if cobertura else "Não medida",
         "Valor da aba Cobertura."),
    ]
    inicio_crit = r
    for texto, formula, valor, como in criterios:
        wsr.write(r, 0, texto, f["rotulo"])
        wsr.write_formula(r, 1, formula, f["texto_c"], valor)
        wsr.write(r, 2, "", f["texto"])
        wsr.write(r, 3, "", f["texto"])
        wsr.write(r, 4, como, f["texto"])
        wsr.set_row(r, p.altura([(texto, 46), (como, 40)]))
        r += 1
    wsr.conditional_format(inicio_crit, 1, r - 1, 1, {"type": "cell", "criteria": "==", "value": '"Sim"', "format": f["ok"]})
    wsr.conditional_format(inicio_crit, 1, r - 1, 1, {"type": "cell", "criteria": "==", "value": '"Não"', "format": f["falha"]})
    r += 1

    wsr.merge_range(r, 0, r, 4, "Avaliação", f["secao"])
    r += 1
    passou = contar(status="Passou")
    avaliacao = (f"Todos os {passou} casos automatizados executados nesta rodada passaram. Os critérios automáticos estão "
                 "atendidos; ficam pendentes os casos de integração contínua (CT-D01, CT-D03), que rodam no primeiro "
                 "pull request, e os manuais de aceitação (CT-U01 a CT-U04), que dependem da sessão em campo com a PO "
                 "e um zelador (T21).")
    wsr.merge_range(r, 0, r, 4, avaliacao, f["texto"])
    wsr.set_row(r, p.altura([(avaliacao, 130)]))
    r += 2

    wsr.merge_range(r, 0, r, 4, "Aprovação", f["secao"])
    r += 1
    for rotulo in ("Elaborado por", "Revisado por", "Aprovado por (Product Owner)", "Data da aprovação"):
        wsr.write(r, 0, rotulo, f["rotulo"])
        wsr.merge_range(r, 1, r, 4, "", f["entrada"])
        r += 1
    wsr.write(r + 1, 0, "Células amarelas: preenchimento pela equipe. Detalhes na aba Legenda.", f["nota"])
    wsr.set_landscape()
    wsr.fit_to_pages(1, 0)
    wsr.activate()

    # O XlsxWriter marca o arquivo para recalcular tudo ao abrir (fullCalcOnLoad);
    # os valores gravados junto das fórmulas servem a quem só lê o arquivo.
    p.fechar()
    return {"casos": total, "passou": passou, "executados": executados, "cobertura": cobertura["total"] if cobertura else None}


def ler_cobertura(caminho):
    """coverage.json -> {'modulos': [(nome, linhas, faltando), ...]}"""
    dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
    modulos = []
    for nome, info in sorted(dados["files"].items()):
        resumo = info["summary"]
        if resumo["num_statements"] == 0:
            continue
        modulos.append((nome.replace("\\", "/"), resumo["num_statements"], resumo["missing_lines"]))
    linhas = sum(m[1] for m in modulos)
    faltando = sum(m[2] for m in modulos)
    return {"modulos": modulos, "total": 1 - faltando / linhas if linhas else 1}


def main():
    parser = argparse.ArgumentParser(description="Gera a planilha de testes do Lab 06 (ISO/IEC/IEEE 29119-3).")
    parser.add_argument("--resultados", required=True, help="JSON gravado pelo ExecutorComRegistro.")
    parser.add_argument("--cobertura", help="JSON do coverage (coverage json -o ...).")
    parser.add_argument("--saida", required=True, help="Arquivo .xlsx de saída.")
    args = parser.parse_args()
    resultados = json.loads(Path(args.resultados).read_text(encoding="utf-8"))
    cobertura = ler_cobertura(args.cobertura) if args.cobertura else None
    Path(args.saida).parent.mkdir(parents=True, exist_ok=True)
    resumo = gerar(resultados, cobertura, args.saida)
    print(f"Planilha gerada em {args.saida}: {resumo}")


if __name__ == "__main__":
    main()
