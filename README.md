# Sistema ZelaH8 - Gestão de Ordens de Serviço

## Como rodar o projeto

1. Clone o repositório.
2. Certifique-se de que o Docker (ou Docker Desktop) está aberto.
3. Na pasta do projeto, rode:
   `docker compose up --build`
4. Acesse no navegador: `http://localhost:8000`

## Comandos úteis
- Parar os contêineres: `docker compose down`
- Rodar migrações: `docker compose exec web python manage.py migrate`
- Criar admin: `docker compose exec web python manage.py createsuperuser`
## Banco de dados após a T04

A T04 tornou o `Usuario` do DER o modelo de autenticação do Django
(`AUTH_USER_MODEL`). Quem já tinha subido o banco antes disso precisa
recriá-lo uma vez (apaga os dados locais):

```
docker compose down -v
docker compose up --build
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
```

O `createsuperuser` cria um usuário com perfil de **coordenação**, que
acessa o Admin em `/admin`. Moradores se cadastram em `/cadastro/`.

## Testes

```
docker compose exec web python manage.py test zeladoria -v 2
```
