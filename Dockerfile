FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORTAL_ENV=production
WORKDIR /srv
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt && useradd --create-home portal && mkdir /backups && chown portal /backups
COPY . .
USER portal
EXPOSE 8000
CMD ["sh","-c","exec gunicorn --workers 2 --threads 2 --bind 0.0.0.0:${PORT:-8000} app:app"]
