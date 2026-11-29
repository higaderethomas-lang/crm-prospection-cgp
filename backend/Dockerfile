# Image de l'API CRM Prospection (facultative : en développement, l'API tourne
# hors Docker, voir README.md). Construire depuis backend/ :
#   docker build -t crm-prospection-api .
#   docker run --rm -p 8021:8021 --env-file .env crm-prospection-api
FROM python:3.12-slim

WORKDIR /srv

COPY --from=ghcr.io/astral-sh/uv:0.12.3 /uv /usr/local/bin/uv

# Lock d'abord : la couche reste en cache tant que les dépendances ne bougent pas.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

# Chromium headless pour le rendu PDF des documents réglementaires
# (app/services/reglementaire.py). Installé sous /srv pour rester lisible par
# l'utilisateur non root.
ENV PLAYWRIGHT_BROWSERS_PATH=/srv/.cache/ms-playwright
RUN uv run playwright install --with-deps chromium

COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./

# Fichiers (STOCKAGE_DOSSIER) et logs : à monter en volume pour les garder.
ENV STOCKAGE_DOSSIER=/srv/donnees/fichiers
RUN mkdir -p /srv/donnees/fichiers logs \
 && useradd --create-home --shell /usr/sbin/nologin app \
 && chown -R app:app /srv
USER app

ENV PATH="/srv/.venv/bin:${PATH}"

EXPOSE 8021
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8021", "--no-access-log", "--no-server-header"]
