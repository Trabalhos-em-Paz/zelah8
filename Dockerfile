# Pega a imagem oficial do Python na versão 3.10
FROM python:3.10-slim

# Diz que todas as saídas de texto do Python vão direto pro terminal
ENV PYTHONUNBUFFERED=1

# Cria uma pasta chamada /app dentro do contêiner e define como local de trabalho
WORKDIR /app

# Copia os arquivos de dependências para o contêiner
COPY requirements.txt requirements-dev.txt /app/

# Instala as bibliotecas. As de desenvolvimento e teste (coverage, XlsxWriter)
# só entram com INSTALAR_DEV=1, que o docker-compose.yml usa localmente; a
# imagem de produção (Render) fica sem elas.
ARG INSTALAR_DEV=0
RUN pip install --no-cache-dir -r requirements.txt \
    && if [ "$INSTALAR_DEV" = "1" ]; then pip install --no-cache-dir -r requirements-dev.txt; fi

# Copia o resto dos arquivos do projeto
COPY . /app/

# Junta os arquivos estáticos (CSS) para o WhiteNoise servir em produção
RUN DJANGO_DEBUG=0 DJANGO_SECRET_KEY=build-apenas python manage.py collectstatic --noinput

# Produção (Render): migra o banco e sobe o gunicorn.
# Localmente o docker-compose.yml substitui este comando pelo runserver.
CMD ["sh", "iniciar.sh"]
