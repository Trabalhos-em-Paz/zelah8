# ZelaH8 — Ordens de serviço da zeladoria do H8

Aplicação web responsiva para abrir, distribuir, executar e acompanhar as
ordens de serviço (OS) da zeladoria do alojamento H8 do ITA. Substitui o
formulário do Google, a planilha de controle e as combinações por mensagem:
o morador abre a OS e acompanha pelo protocolo, a coordenação analisa e
atribui, e o zelador dá o "check" pelo celular, mesmo sem rede.

Feita em Django 4.2 + PostgreSQL, roda em Docker e está pronta para o Render.
Projeto da disciplina CSI-28 (ITA, 2026); requisitos no Documento de
Requisitos (Lab 02), arquitetura no Relatório Descritivo (Lab 03) e testes no
Plano de Testes (Lab 05).

| Zelador no celular | Morador acompanhando a OS | Coordenação no computador |
|---|---|---|
| ![Lista do zelador](docs/imagens/zelador_lista.png) | ![Detalhe da OS do morador](docs/imagens/morador_os.png) | ![Painel da coordenação](docs/imagens/coordenacao_painel.png) |

## Sumário

1. [Como rodar](#1-como-rodar)
2. [Contas de demonstração](#2-contas-de-demonstração)
3. [Como usar](#3-como-usar)
4. [Páginas](#4-páginas)
5. [Ciclo de vida da OS](#5-ciclo-de-vida-da-os)
6. [Organização do código](#6-organização-do-código)
7. [Testes](#7-testes)
8. [Implantação (Render + Neon)](#8-implantação-render--neon)
9. [Referência rápida](#9-referência-rápida)

---

## 1. Como rodar

### Com Docker (recomendado)

Pré-requisito: Docker Desktop aberto, com "Engine running".

```bash
# 1. Sobe o banco (PostgreSQL 15) e o site; deixe este terminal aberto
docker compose up --build

# 2. Em outro terminal, na mesma pasta: cria as tabelas (inclui os 233 apartamentos do H8)
docker compose exec web python manage.py migrate

# 3. Dados de demonstração: contas dos três perfis, materiais e uma OS em cada status
docker compose exec web python manage.py carregar_demonstracao

# 4. (Opcional) Sua própria conta de coordenação
docker compose exec web python manage.py createsuperuser
```

Abra http://localhost:8000 e entre com uma das [contas de demonstração](#2-contas-de-demonstração).

> **Já tinha um banco local de antes da T04?** O `Usuario` do DER passou a
> ser o modelo de login do Django. Recrie o banco uma vez (apaga os dados
> locais): `docker compose down -v` e repita os passos acima.

### Sem Docker

Pré-requisitos: Python 3.10 a 3.12 e um PostgreSQL acessível.

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows  (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt -r requirements-dev.txt

# Banco: crie o usuário e o banco no PostgreSQL (o usuário precisa de CREATEDB para os testes)
#   CREATE ROLE zelah8_user LOGIN PASSWORD 'senha_secreta' CREATEDB;
#   CREATE DATABASE zelah8_db OWNER zelah8_user;
set DB_HOST=localhost              # PowerShell: $env:DB_HOST="localhost"  |  Linux/macOS: export DB_HOST=localhost
set DB_PORT=5432                   # PowerShell: $env:DB_PORT="5432"       |  Linux/macOS: export DB_PORT=5432

python manage.py migrate
python manage.py carregar_demonstracao
python manage.py runserver
```

As variáveis `DB_NAME`, `DB_USER` e `DB_PASSWORD` têm os mesmos padrões do
`docker-compose.yml` (`zelah8_db`, `zelah8_user`, `senha_secreta`).

## 2. Contas de demonstração

Criadas por `python manage.py carregar_demonstracao`. Senha de todas:
**`Demo!2026zelah8`** (ou a que você passar em `--senha`).

| Perfil | E-mail | Para ver |
|---|---|---|
| Coordenação | `coordenacao@zelah8.demo` | Painel, atendimento, materiais, apartamentos, relatórios |
| Zelador | `ze@zelah8.demo` | Uma OS em andamento e uma aguardando material |
| Zelador | `carlos@zelah8.demo` | Uma OS concluída, com material registrado |
| Morador | `ana@zelah8.demo` (A-101) | OS recebida e OS aguardando material |
| Morador | `bruno@zelah8.demo` (B-202) | OS em análise e OS concluída |
| Morador | `carla@zelah8.demo` (E-105) | OS em andamento e OS recusada (ar-condicionado) |

O domínio `@zelah8.demo` é fictício. O comando se recusa a rodar com
`DJANGO_DEBUG=0` (produção); num ambiente de teste publicado use
`--forcar --senha "<outra senha>"`.

## 3. Como usar

O sistema tem três perfis, e cada um vê só o que pode usar. As páginas
`/ajuda/morador/` e `/ajuda/equipe/` trazem este passo a passo dentro do
próprio site, sem precisar de login.

### Morador

1. **Crie a conta** em `/cadastro/`: nome, e-mail institucional `@ga.ita.br`,
   celular (WhatsApp), bloco e número do apartamento e senha. A lista de
   números muda conforme o bloco.
2. **Abra uma OS** em *Abrir OS*: tipo de problema (estrutural, instalação,
   hidráulica, elétrica, outros), descrição e quando o zelador pode entrar.
   Você recebe um **protocolo** (ex.: `H8-XURCH9`). Emergências (cano
   estourado, esgoto, chuveiro queimado, faísca...) já entram com prioridade
   imediata.
3. **Acompanhe** em *Minhas OS*: cada OS mostra o status, o que ele quer
   dizer, o andamento com datas e as observações. Você pode deixar uma
   **observação** para o zelador e a coordenação.
4. Serviços que a zeladoria não faz (ar-condicionado, geladeira) são
   **recusados com uma orientação**, que aparece na tela da OS.
5. Mudou de apartamento? Atualize em *Meu apartamento* (pede a senha). As
   OS antigas continuam em Minhas OS.

### Zelador (celular)

1. Ao entrar, **Minhas OS** mostra só as OS atribuídas a você, da mais
   urgente para a menos urgente, com o apartamento, o problema e quando dá
   para entrar. Dica: "Adicionar à tela inicial" no navegador do celular.
2. Na OS, a ação principal é **Concluir (dar o check)**. Antes, se usou
   material, abra *Registrar material usado*.
3. **Faltou material?** Abra *Falta material*, escolha o item e comente se
   quiser: a coordenação é avisada para comprar e a OS passa a "Aguardando
   material". Quando o material chegar: **Material chegou: retomar o serviço**.
4. **Sem rede no alojamento** dá para continuar: as telas já abertas
   funcionam, e o check, o material e as observações ficam salvos no celular
   (aviso "envio salvo no celular"). Quando a conexão volta, tudo é enviado
   na ordem, e cada ação vale uma vez só, mesmo que o envio se repita.

![OS na tela do zelador](docs/imagens/zelador_os.png)

### Coordenação (computador)

1. **Painel** (`/coordenacao/`): todas as OS, com a contagem por status,
   busca (protocolo, descrição ou nome) e filtros por categoria, bloco,
   apartamento, zelador, prioridade e restrição financeira; "Mais urgentes
   primeiro" ordena pela prioridade.
2. **Atender uma OS** (clique no protocolo), no bloco *Atendimento*:
   - **Categorizar**: confirme o tipo e a prioridade (já vem sugerida) e, se
     souber, escolha o zelador;
   - **Atribuir**: a OS passa a "Em andamento" e aparece no celular do zelador;
   - **Recusar**, se o serviço não é da zeladoria: motivo e orientação ao morador;
   - a tela mostra o contato do morador (WhatsApp), o histórico com autores,
     o material usado, as observações, a reincidência e a restrição financeira.
3. **Nova OS** (`/coordenacao/nova-os/`): registre problemas relatados por
   quem não tem conta, como a equipe de limpeza (origem "Terceiro").
4. **Materiais** (o número no menu são os avisos abertos): o que os
   zeladores pediram para comprar. *Material reposto* resolve os avisos e
   devolve ao atendimento as OS que só esperavam por ele.
5. **Apartamentos**: histórico de OS de cada unidade, OS por categoria com o
   selo "Reincidente" (2 ou mais da mesma categoria em 180 dias) e a
   restrição financeira (inadimplência), que só a coordenação vê.
6. **Relatórios**: indicadores do período (abertas, concluídas, em aberto,
   recusadas, tempo médio de atendimento), distribuições, desempenho por
   zelador, reincidência e material consumido; *Baixar planilha (CSV)* abre
   direto no Excel.
7. **Cadastros** (Admin): apartamentos, usuários (zeladores e coordenação),
   materiais e consulta das OS. No Admin, status e zelador são só leitura:
   o ciclo da OS passa sempre pela tela da OS.

![Relatórios](docs/imagens/coordenacao_relatorios.png)

## 4. Páginas

| Endereço | Quem acessa | Para quê |
|---|---|---|
| `/entrar/`, `/sair/` | Todos | Login com e-mail e senha |
| `/cadastro/` | Visitante | Criar conta de morador |
| `/ajuda/`, `/ajuda/morador/`, `/ajuda/equipe/` | Todos, sem login | Orientação de uso (T24) |
| `/minhas-os/` | Morador | Lista das OS que ele abriu |
| `/os/nova/` | Morador | Abrir uma OS |
| `/meu-apartamento/` | Morador | Mudar de apartamento |
| `/os/<protocolo>/` | Dono da OS, zelador atribuído e coordenação | Situação, andamento, observações e, para a coordenação, o atendimento |
| `/zelador/` | Zelador | OS atribuídas a ele (funciona sem rede) |
| `/zelador/os/<protocolo>/` | Zelador atribuído | OS no celular, com o check (funciona sem rede) |
| `/coordenacao/` | Coordenação | Painel com todas as OS |
| `/coordenacao/nova-os/` | Coordenação | OS relatada por terceiro |
| `/coordenacao/materiais/` | Coordenação | Avisos de falta e consumo |
| `/coordenacao/apartamentos/` e `/coordenacao/apartamentos/<A-101>/` | Coordenação | Histórico por unidade, reincidência e restrição |
| `/coordenacao/relatorios/` | Coordenação | Relatórios e exportação CSV |
| `/admin/` | Coordenação | Cadastros |
| `/saude/` | Todos | Verificação de saúde (aplicação e banco) |

Regras de acesso: sem login, a página leva a `/entrar/`; um perfil que abre
a página de outro recebe "Acesso negado" (403); uma OS que o usuário não pode
ver responde "Página não encontrada" (404), mesmo digitando o protocolo certo
na URL (RNF05). A verificação é feita na consulta ao banco, não só na tela.

## 5. Ciclo de vida da OS

Figura 3 do Relatório Descritivo, implementada em `zeladoria/maquina_estados.py`.
Toda mudança grava o histórico (quem, de, para, quando).

```mermaid
stateDiagram-v2
    [*] --> RECEBIDO: morador abre (RF01)
    RECEBIDO --> AGUARDANDO_ANALISE: coordenação categoriza (RF05)
    RECEBIDO --> RECUSADO: serviço não atendido (RF11)
    AGUARDANDO_ANALISE --> EM_ANDAMENTO: coordenação atribui (RF04)
    AGUARDANDO_ANALISE --> RECUSADO: serviço não atendido (RF11)
    EM_ANDAMENTO --> AGUARDANDO_MATERIAL: falta material (RF16)
    AGUARDANDO_MATERIAL --> EM_ANDAMENTO: material disponível
    EM_ANDAMENTO --> CONCLUIDO: check do zelador (RF09)
    CONCLUIDO --> [*]
    RECUSADO --> [*]
```

| Transição | Quem pode |
|---|---|
| Categorizar, atribuir, recusar | Coordenação |
| Falta de material, retomar, concluir | Zelador da OS ou coordenação |
| Qualquer mudança | Nunca o morador; nunca a partir de CONCLUIDO ou RECUSADO |

## 6. Organização do código

Monólito modular em três camadas, com o MTV do Django (Lab 03, Figura 1).

| Arquivo | Camada | O que faz |
|---|---|---|
| `zeladoria/models.py` | Persistência | Entidades do DER, restrições CHECK, consultas do `OrdemServicoManager` |
| `zeladoria/dominio.py` | Domínio | Enumerações (perfil, categoria, prioridade, status, origem) |
| `zeladoria/maquina_estados.py` | Aplicação | Transições permitidas e perfis autorizados (RF07) |
| `zeladoria/servicos.py` | Aplicação | Regras de negócio: protocolo, política de acesso, ciclo da OS, prioridade, materiais, apartamentos, consultas, envio idempotente |
| `zeladoria/relatorios.py` | Aplicação | Indicadores e exportação CSV (RF18) |
| `zeladoria/views.py`, `urls.py`, `forms.py` | Apresentação | Telas e ações; não mudam o status diretamente |
| `zeladoria/templates/`, `static/` | Apresentação | HTML, CSS e a fila offline (`js/fila-offline.js`) |
| `zeladoria/templates/zeladoria/zelador/sw.js` | Apresentação | Service worker da tela do zelador |
| `zeladoria/admin.py` | Apresentação | Cadastros no Django Admin |
| `zeladoria/management/commands/` | Operação | `carregar_demonstracao`, `garantir_coordenacao`, `verificar_implantacao` |
| `zeladoria/migrations/` | Persistência | 0001 a 0011, inclusive a carga dos apartamentos e as correções DEF-01/DEF-02 |

## 7. Testes

A suíte tem **182 casos automatizados** em `zeladoria/tests/`, um arquivo por
assunto, cada teste com o ID do caso do Plano de Testes (ex.: `CT-E01`) e,
nos novos, os passos e o resultado esperado no docstring.

```bash
# Com Docker
docker compose exec web python manage.py test zeladoria -v 2

# Sem Docker (com o banco local configurado)
python manage.py test zeladoria -v 2

# Um arquivo só
python manage.py test zeladoria.tests.test_maquina_estados -v 2

# Cobertura (critério do plano: pelo menos 85 %)
coverage run manage.py test zeladoria && coverage report
```

Resultado esperado: `Ran 182 tests ... OK`. No contêiner, onde o Playwright
não está instalado, os seis casos de navegador são pulados: `OK (skipped=6)`.

**Testes no navegador real** (`--tag=sistema`): ciclo completo, tela de
celular de 375 px, alvos de toque, check sem rede e service worker. Usam o
Playwright e são pulados quando ele não está instalado (como no contêiner):

```bash
pip install -r requirements-navegador.txt
python -m playwright install chromium      # ou use um navegador já instalado:
set ZELAH8_NAVEGADOR=chrome                # "chrome" ou "msedge"
python manage.py test zeladoria --tag=sistema -v 2
```

| Arquivo | O que cobre |
|---|---|
| `test_models.py`, `test_migracoes.py` | Restrições do DER, CHECK no banco, conversão do DEF-02 |
| `test_servicos.py`, `test_maquina_estados.py` | Protocolo, política de acesso, transições e perfis (RF07) |
| `test_autenticacao.py`, `test_mudanca_apartamento.py` | Login, cadastro, Admin, troca de apartamento |
| `test_ordens_servico.py`, `test_painel_coordenacao.py` | Abertura, Minhas OS, visibilidade, painel |
| `test_atendimento_coordenacao.py`, `test_priorizacao.py` | Categorizar, atribuir, recusar, priorizar |
| `test_zelador.py`, `test_zelador_navegador.py` | Tela do zelador, check idempotente, fila offline, usabilidade |
| `test_observacoes.py`, `test_materiais.py`, `test_apartamentos.py` | RF10, RF15, RF16, RF13 e RF14 |
| `test_terceiros.py`, `test_relatorios.py` | RF12 e RF18 |
| `test_ciclo_completo.py` | Ciclo de ponta a ponta no navegador e por HTTP (T19) |
| `test_implantacao.py`, `test_ajuda.py` | Deploy, saúde, dados de demonstração, páginas de orientação |

### Planilha de testes do Lab 06

`docs/testes/ZelaH8_Lab06_PlanilhaTestes.xlsx` traz os resultados no modelo
da ISO/IEC/IEEE 29119-3 (resumo de conclusão, casos, execuções, defeitos,
rastreabilidade, cobertura e legenda). Para gerar de novo a partir de uma
execução real:

```bash
python manage.py test zeladoria --testrunner zeladoria.tests.registro.ExecutorComRegistro \
    --resultados docs/testes/resultados.json
coverage json -o docs/testes/cobertura.json          # depois de um "coverage run"
python ferramentas/planilha_testes.py --resultados docs/testes/resultados.json \
    --cobertura docs/testes/cobertura.json --saida docs/testes/ZelaH8_Lab06_PlanilhaTestes.xlsx
```

Os casos manuais (CT-U01 a CT-U04) são preenchidos pela equipe na validação
em campo, seguindo `docs/roteiro_validacao_campo.md`.

### Integração contínua

`.github/workflows/testes.yml` roda a suíte completa (PostgreSQL 15 e
Chromium, cobertura mínima de 85 %) a cada pull request e a cada push na
`main`, e um segundo job sobe o `docker compose` numa máquina limpa e roda
a verificação pós-deploy. Marque o workflow como obrigatório nas regras da
`main` no GitHub.

## 8. Implantação (Render + Neon)

Ambiente **só para testes**: no plano gratuito o site "dorme" após 15 min
sem acesso e leva cerca de 1 minuto para acordar. Não use senhas reais.

1. **Banco no Neon** (https://neon.com): crie o projeto `zelah8` na região
   AWS US East (N. Virginia) e copie a *connection string* **sem pooling**
   (`postgresql://usuario:senha@ep-....us-east-1.aws.neon.tech/neondb?sslmode=require`).
2. **Site no Render** (https://render.com): autorize o app do Render no
   repositório, escolha **New → Blueprint** e o repositório; o `render.yaml`
   já define o serviço. Preencha `DATABASE_URL` (Neon), `ZELAH8_ADMIN_EMAIL`
   e `ZELAH8_ADMIN_SENHA` (primeira conta da coordenação) e clique em **Apply**.
3. A cada deploy, o `iniciar.sh` aplica as migrações (inclusive a carga dos
   apartamentos), garante a conta da coordenação e sobe o gunicorn. O
   Render só troca de versão quando `/saude/` responde.
4. Depois do deploy, confira o ambiente:
   ```bash
   python manage.py verificar_implantacao https://zelah8.onrender.com
   python manage.py verificar_implantacao https://zelah8.onrender.com \
       --email <morador de teste> --senha <senha> --abrir-os
   ```

## 9. Referência rápida

### Variáveis de ambiente

| Variável | Para quê |
|---|---|
| `DJANGO_DEBUG` | `0` em produção; sem ela vale `1` (desenvolvimento) |
| `DJANGO_SECRET_KEY` | Chave secreta; o Render gera sozinho pelo `render.yaml` |
| `DATABASE_URL` | Endereço do banco (Neon); sem ela valem `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` |
| `DJANGO_ALLOWED_HOSTS` | Domínios extras, separados por vírgula (o do Render entra sozinho) |
| `ZELAH8_ADMIN_EMAIL`, `ZELAH8_ADMIN_SENHA`, `ZELAH8_ADMIN_NOME` | Conta inicial da coordenação no deploy |
| `ZELAH8_DOMINIOS_EMAIL` | Domínios aceitos no cadastro de morador; padrão `ga.ita.br` |
| `ZELAH8_NAVEGADOR` | Navegador dos testes de sistema: vazio (Chromium do Playwright), `chrome` ou `msedge` |
| `ZELAH8_VERIFICAR_EMAIL`, `ZELAH8_VERIFICAR_SENHA` | Conta usada pelo `verificar_implantacao` |

### Comandos úteis

| Comando | Para quê |
|---|---|
| `docker compose down` / `docker compose down -v` | Parar / parar e apagar o banco local |
| `docker compose logs web --tail 50` | Ver os logs do Django |
| `python manage.py migrate` | Aplicar as migrações |
| `python manage.py carregar_demonstracao` | Contas, materiais e OS de demonstração |
| `python manage.py createsuperuser` | Criar conta da coordenação |
| `python manage.py verificar_implantacao <url>` | Conferir um ambiente publicado |

### Como contribuir

Processo do Lab 04 (Controle de Configuração): card no GitHub Projects ligado
ao requisito; branch a partir da `main` (`feat/<descrição>` ou
`fix/<descrição>`); commits no formato `feat: ...`, `fix: ...`, `test: ...`,
`docs: ...`; pull request ligado ao card, revisado por outro integrante, com
a suíte passando e os testes da tarefa no mesmo PR.
