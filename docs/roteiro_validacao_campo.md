# Roteiro da validação em campo (T20, T21)

Sessão de uso real do ZelaH8 com a Product Owner (Ivonete) e um zelador, no
alojamento H8, com a rede do próprio alojamento. Executa os casos manuais
CT-U01 a CT-U04 do Plano de Testes (Lab 05, seção 6.2). Os resultados vão
para a aba **Casos de Teste** da planilha do Lab 06
(`docs/testes/ZelaH8_Lab06_PlanilhaTestes.xlsx`), e cada problema vira um
defeito (aba **Defeitos**) ou uma tarefa das T22 e T23.

## 1. Preparação (na véspera)

| Item | Como | Responsável |
|---|---|---|
| Ambiente | Ambiente de teste publicado (Render) ou um notebook com `docker compose up` na rede do H8 | Coordenador da quinzena |
| Saúde | `python manage.py verificar_implantacao <endereço>` sem erros | Coordenador da quinzena |
| Dados | `python manage.py carregar_demonstracao` (no Render: `--forcar --senha <senha>`) | Coordenador da quinzena |
| Contas reais | Conta de coordenação da PO e conta de zelador criadas no Admin | PO e coordenador |
| Aparelhos | Celular do zelador (Android ou iOS) e computador da coordenação; um celular de morador voluntário | Equipe |
| Registro | Esta folha impressa, cronômetro e câmera para as evidências | Observador |

Regras para quem observa: não ajudar durante a tarefa (só se a pessoa travar
por mais de 2 minutos, e anotar), anotar onde houve dúvida e cronometrar.

## 2. Tarefas

### CT-U01 — Morador abre uma OS sem ajuda (RNF02)

1. Entregar ao morador voluntário um celular com o endereço aberto.
2. Pedir: "Crie a sua conta e peça o conserto de uma tomada do seu quarto".
3. Cronometrar do primeiro toque até aparecer o protocolo.

**Aprovado se:** a OS é aberta sem ajuda em até **2 minutos** depois da conta
criada, e o morador sabe dizer onde acompanhar (Minhas OS).

### CT-U02 — Zelador conclui uma OS com uma mão, sem ajuda (RNF02, RF09)

1. A coordenação atribui ao zelador a OS aberta no CT-U01.
2. Pedir ao zelador, em pé e segurando uma ferramenta na outra mão: "Encontre
   a OS e marque como feita".

**Aprovado se:** o zelador encontra a OS e dá o check sem ajuda, usando só uma
mão, sem tocar em botão errado.

### CT-U03 — Sessão com a rede real do alojamento (RNF03)

1. No ponto do alojamento com pior sinal (escada, área de serviço), o zelador
   abre a lista de OS e uma OS que já tinha aberto antes.
2. Ligar o modo avião, registrar um material e dar o check em outra OS.
3. Conferir o aviso "envio salvo no celular".
4. Desligar o modo avião e esperar até 1 minuto.

**Aprovado se:** as telas abrem sem rede, o aviso aparece, e depois da volta
da rede a coordenação vê a OS concluída e o material registrado, **uma única
vez** (sem check duplicado no andamento).

### CT-U04 — Revisão visual em aparelhos reais (RNF01)

Em pelo menos um Android e um iOS, abrir: login, Abrir OS, Minhas OS, detalhe
da OS, Minhas OS do zelador, detalhe do zelador, painel e relatórios.

**Aprovado se:** nenhuma tela tem rolagem para o lado, textos cortados ou
botões sobrepostos; os botões são fáceis de tocar.

### Demonstração do fluxo da coordenação à PO (T15)

Com a PO no computador: painel, filtros, categorizar e atribuir, recusar
com orientação, avisos de falta de material, histórico de um apartamento,
restrição financeira e relatório com a planilha exportada. Anotar as
decisões da PO, em especial as suposições abaixo.

## 3. Decisões a confirmar com a PO

| Ponto | Proposta implementada | Onde mudar |
|---|---|---|
| DEF-02: valores das categorias | Estrutural, instalação, hidráulica, elétrica e outros (Lab 02 e planilha atual) | `zeladoria/dominio.py` e migração |
| Reincidência | 2 ou mais OS da mesma categoria no apartamento em 180 dias | `ConsultasService` em `servicos.py` |
| Prioridade sugerida | Palavras de urgência em hidráulica/elétrica = imediata; instalação simples = baixa | `SugestorPrioridade` em `servicos.py` |
| Transições e perfis | Coordenação faz todas; zelador só as da execução (Figura 3) | `maquina_estados.py` |
| Observações | Visíveis para morador, zelador da OS e coordenação | `_observacoes.html` |
| Admin | Status e zelador só mudam pela tela da OS (DEF-05) | `admin.py` |

## 4. Registro dos resultados

Para cada caso: data, aparelho, rede (Wi-Fi do H8, 4G, modo avião), resultado
(aprovado, aprovado com ressalvas, reprovado), tempo medido, observações e o
número da evidência (foto ou captura). Preencher as colunas de execução da
aba **Casos de Teste** da planilha e abrir um card de defeito para cada
reprovação.
