# Sistema ZelaH8 - Gestão de Ordens de Serviço

Aplicação web para abrir, acompanhar e gerenciar as ordens de serviço (OS)
da zeladoria do alojamento H8. Feita em Django + PostgreSQL, roda em Docker.

## Como rodar o projeto

1. Clone o repositório.
2. Abra o Docker Desktop e espere aparecer "Engine running".
3. Na pasta do projeto, suba os contêineres:
   ```
   docker compose up --build
   ```
   O terminal fica mostrando os logs; deixe-o aberto.
4. Em outro terminal, na mesma pasta, crie as tabelas e o primeiro usuário
   da coordenação:
   ```
   docker compose exec web python manage.py migrate
   docker compose exec web python manage.py createsuperuser
   ```
   O `createsuperuser` pede e-mail, nome e senha. Esse usuário tem perfil de
   **coordenação** e acessa os cadastros.
5. Acesse no navegador: http://localhost:8000

### Já tinha subido o banco antes da T04?

A T04 tornou o `Usuario` do DER o modelo de autenticação do Django
(`AUTH_USER_MODEL`). Quem subiu o banco antes disso precisa recriá-lo uma
vez (apaga os dados locais):

```
docker compose down -v
docker compose up --build
```

Depois repita o passo 4.

## Como usar o site

O sistema tem três perfis. Cada um vê só o que pode usar.

| Perfil | Como recebe a conta | O que faz |
|---|---|---|
| Coordenação | `createsuperuser` ou criada por outra pessoa da coordenação no Admin | Acompanha todas as OS no painel (`/coordenacao/`), cadastra apartamentos, usuários e materiais e edita OS no Admin |
| Morador | Cria a própria conta em `/cadastro/` com o e-mail `@ga.ita.br`, celular (WhatsApp), bloco e número | Abre OS do seu apartamento, acompanha o andamento e atualiza o apartamento quando muda |
| Zelador | Criada pela coordenação no Admin | Por enquanto só entra no sistema; a tela com as OS atribuídas vem na T16 |

### Primeiro uso (passo a passo)

1. **Entre como coordenação** em http://localhost:8000/entrar/ com o usuário
   do `createsuperuser` e clique em **Cadastros** (ou acesse `/admin/`).
2. **(Opcional) Cadastre zeladores** em *Usuários → Adicionar*, com perfil
   *Zelador* e sem apartamento.
3. Clique em **Sair** e acesse http://localhost:8000/cadastro/ para
   **criar uma conta de morador**: nome, e-mail, **bloco**, **número** do
   apartamento e senha. A lista de números muda conforme o bloco escolhido
   e só mostra apartamentos cadastrados. Ao concluir, você já entra logado.
4. Em **Abrir OS**, escolha o tipo de problema, descreva o que está
   acontecendo e diga quando o zelador pode entrar no apartamento.
5. Depois de enviar, aparece o **protocolo** da OS (ex.: `H8-XURCH9`) e o
   status *Recebido*. Em **Minhas OS** ficam todas as suas solicitações,
   com o andamento de cada uma.
6. De volta como coordenação, em *Ordens de serviço* no Admin, dá para
   ver todas as OS, filtrar por status, categoria e bloco, e mudar o status.
   Cada mudança aparece no andamento que o morador vê.

### Apartamentos

Os 233 apartamentos do H8 já vêm cadastrados pela migração
`0004_carga_apartamentos_h8` (roda no `migrate`):

| Bloco | Apartamentos |
|---|---|
| A | 101 a 142 |
| B | 201 a 241 |
| C | 301 a 330 |
| D, E | 101 a 108 e 201 a 208 |
| F, G | 101 a 108, 201 a 208 e 301 a 308 |
| H, I | 101 a 110 e 201 a 210 |

Apartamento novo ou corrigido é cadastrado pela coordenação no Admin, em
*Apartamentos*; ele aparece automaticamente no cadastro de morador. No
Admin, a busca aceita o formato da tela, por exemplo `D-201` ou `D-2`.

### Painel da coordenação

Ao entrar, a coordenação cai no **Painel** (`/coordenacao/`), com todas as
OS da mais recente para a mais antiga. No topo, a contagem por status serve
de atalho para cada fila. Dá para filtrar por categoria, bloco, apartamento
(ex.: `A-101`) e zelador (inclusive "Sem zelador"), e buscar por protocolo,
trecho da descrição ou nome de quem abriu. Clicar no protocolo abre o
detalhe da OS. Categorizar, atribuir e mudar status pelo painel chegam nas
tarefas T12 e T13; até lá, isso é feito no Admin.

### Celular para contato

No cadastro o morador informa o celular (WhatsApp), aceito em formatos como
`(12) 99999-9999` ou `+55 12 99999-9999` e gravado como `+5512999999999`.
Só a coordenação vê o número, no Admin, com um link que abre a conversa no
WhatsApp na ficha do usuário e na OS (contato de quem abriu).

### Mudança de apartamento

De um ano para o outro é comum o morador mudar de apartamento. Ele mesmo
atualiza em **Meu apartamento** (`/meu-apartamento/`), escolhendo bloco e
número e confirmando com a senha. A coordenação também pode trocar no Admin,
em *Usuários*.

- As OS antigas continuam ligadas ao apartamento em que foram abertas (o
  histórico por apartamento não se perde) e o morador continua vendo-as em
  Minhas OS. As OS novas já saem com o apartamento novo.
- Cada troca fica registrada, com quem fez e quando, em *Mudanças de
  apartamento* no Admin e na ficha do usuário.

### Páginas

| Endereço | Quem acessa | Para quê |
|---|---|---|
| `/entrar/` | Todos | Login com e-mail e senha |
| `/cadastro/` | Visitante | Criar conta de morador |
| `/minhas-os/` | Morador | Lista das OS que ele abriu |
| `/os/nova/` | Morador | Abrir uma OS |
| `/meu-apartamento/` | Morador | Mudar de apartamento (pede a senha) |
| `/os/<protocolo>/` | Dono da OS, zelador atribuído e coordenação | Situação e andamento da OS |
| `/coordenacao/` | Coordenação | Painel com todas as OS, busca e filtros |
| `/admin/` | Coordenação | Cadastros e gestão das OS |

Regras de acesso: quem não tem login é levado para `/entrar/`; um perfil
que abre página de outro perfil recebe "Acesso negado" (403); uma OS que o
usuário não pode ver responde "Página não encontrada" (404), mesmo que ele
digite o protocolo certo na URL (RNF05).

## Testes

Com os contêineres rodando:

```
docker compose exec web python manage.py test zeladoria -v 2
```

Resultado esperado: `Ran 109 tests ... OK (expected failures=2)`. As duas falhas esperadas
(CT-M24 e CT-M25) documentam o defeito DEF-01 (enumerações sem CHECK no
banco) e não fazem a suíte falhar.

Os testes ficam em `zeladoria/tests/`, um arquivo por assunto:

| Arquivo | O que cobre |
|---|---|
| `test_models.py` | Restrições do DER (unicidade, cascata, domínios) |
| `test_servicos.py` | Protocolo, abertura de OS e política de acesso |
| `test_autenticacao.py` | Login, logout, cadastro e acesso ao Admin |
| `test_ordens_servico.py` | Abertura, Minhas OS, visibilidade por perfil e layout |
| `test_implantacao.py` | Configuração de produção e conta inicial no deploy |
| `test_mudanca_apartamento.py` | Troca de apartamento pelo morador e pela coordenação |
| `test_painel_coordenacao.py` | Painel da coordenação: lista, filtros, busca, contagem e paginação |

Para rodar um arquivo só:

```
docker compose exec web python manage.py test zeladoria.tests.test_servicos -v 2
```

Cada teste traz no comentário o ID do caso (ex.: `CT-V04`) do Plano de
Testes (Lab 05). Toda funcionalidade nova entra com os seus testes no mesmo
pull request.

## Teste online (Render + Neon, gratuito)

Ambiente **só para testes**: no plano gratuito o site "dorme" após 15 min
sem acesso e leva cerca de 1 minuto para acordar. Não use senhas reais.

O site roda no **Render** (a partir deste repositório) e o banco no **Neon**
(PostgreSQL gratuito, 1 GB, sem data para expirar).

### 1. Criar o banco no Neon

1. Crie uma conta em https://neon.com (dá para entrar com o GitHub).
2. Crie um projeto `zelah8` na região **AWS US East (N. Virginia)**, a mesma
   do serviço no Render.
3. Em *Connect*, copie a **connection string** sem pooling (desmarque
   *Connection pooling*). Ela tem o formato
   `postgresql://usuario:senha@ep-....us-east-1.aws.neon.tech/neondb?sslmode=require`.

### 2. Criar o site no Render

1. Crie uma conta em https://render.com entrando com o GitHub.
2. O Render precisa de acesso ao repositório `rmarmac/zelah8`, que é privado.
   Quem for dono ou admin do repositório autoriza o app do Render no GitHub.
3. No Render: **New → Blueprint**, escolha o repositório e a branch. O
   arquivo `render.yaml` já define o serviço. Preencha:
   - `DATABASE_URL`: a connection string do Neon;
   - `ZELAH8_ADMIN_EMAIL` e `ZELAH8_ADMIN_SENHA`: a primeira conta da
     coordenação (mínimo 8 caracteres).
4. Clique em **Apply** e espere o build (alguns minutos). O endereço fica
   em algo como `https://zelah8.onrender.com`.

A cada deploy o `iniciar.sh` roda as migrações (que também cadastram os
233 apartamentos), garante a conta da coordenação (sem trocar a senha se ela
já existir) e sobe o gunicorn. Cada `git push` na branch escolhida gera um
novo deploy automático.

### Variáveis de ambiente

| Variável | Para quê |
|---|---|
| `DJANGO_DEBUG` | `0` em produção; sem ela vale `1` (desenvolvimento) |
| `DJANGO_SECRET_KEY` | Chave secreta; o Render gera sozinho pelo `render.yaml` |
| `DATABASE_URL` | Endereço do banco (Neon); sem ela vale o banco do docker compose |
| `DJANGO_ALLOWED_HOSTS` | Domínios extras, separados por vírgula (o do Render entra sozinho) |
| `ZELAH8_ADMIN_EMAIL`, `ZELAH8_ADMIN_SENHA`, `ZELAH8_ADMIN_NOME` | Conta inicial da coordenação |
| `ZELAH8_DOMINIOS_EMAIL` | Domínios aceitos no cadastro de morador; padrão `ga.ita.br` |

O `docker compose` local continua igual: sem essas variáveis, o sistema
usa as configurações de desenvolvimento.

## Comandos úteis

- Parar os contêineres: `docker compose down`
- Apagar também o banco local: `docker compose down -v`
- Ver os logs do Django: `docker compose logs web --tail 50`
- Rodar migrações: `docker compose exec web python manage.py migrate`
- Criar usuário da coordenação: `docker compose exec web python manage.py createsuperuser`

## Como contribuir

Segue o processo do Lab 04 (Controle de Configuração):

1. Crie o card da tarefa no GitHub Projects, ligado ao requisito.
2. Crie a branch a partir da `main`: `feat/<descricao>` para funcionalidade
   e `fix/<descricao>` para correção.
3. Commits no formato convencional: `feat: ...` ou `fix: ...`.
4. Abra o pull request ligado ao card; outro integrante revisa.
5. Com a aprovação e os testes passando, faça o merge e mova o card para
   "Concluído".
