# --- Bibliothèques d'interface : aucune dépendance à un CDN à l'exécution
FROM node:24-alpine AS front
WORKDIR /front
COPY package.json package-lock.json vendor.mjs ./
RUN npm ci --ignore-scripts --no-audit --no-fund && npm run vendor

# --- Application
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    FLASK_APP=wsgi.py

WORKDIR /app

RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin foncier

# Toutes les dépendances ont des wheels : aucun compilateur nécessaire
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
COPY --from=front /front/static/vendor static/vendor

# Seuls les téléversements et les pièces privées sont accessibles en écriture
RUN chmod 755 docker-entrypoint.sh && install -d -o foncier -g foncier -m 700 documents \
    && chown -R foncier:foncier static/uploads

USER foncier

EXPOSE 5000

HEALTHCHECK --interval=15s --timeout=5s --start-period=40s --retries=5 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:5000/healthz', timeout=4)"]

ENTRYPOINT ["./docker-entrypoint.sh"]
CMD ["gunicorn", "--config", "gunicorn.conf.py", "wsgi:app"]
