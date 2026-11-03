#!/bin/sh
# Inicialização em produção (Render): prepara o banco e sobe o servidor.
# Localmente o docker compose usa o runserver e não passa por aqui.
set -e

echo "Aplicando migrações (inclui a carga dos apartamentos do H8)..."
python manage.py migrate --noinput

python manage.py garantir_coordenacao

echo "Subindo o servidor na porta ${PORT:-8000}..."
exec gunicorn core.wsgi:application \
    --bind "0.0.0.0:${PORT:-8000}" \
    --workers "${WEB_CONCURRENCY:-2}" \
    --timeout 60 \
    --access-logfile -
