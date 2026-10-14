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