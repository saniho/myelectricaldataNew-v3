# =============================================================================
# MyElectricalData — application autonome (mode client), un seul conteneur.
#
# Front (nginx, port 80) + API (uvicorn, 127.0.0.1:8000) dans la même image.
# Données dans un fichier SQLite du volume /app/data : aucune dépendance
# PostgreSQL, aucun add-on, aucun patch appliqué à la construction.
#
# Construction :  docker build -t myelectricaldata .
# Démarrage   :  docker run -d -p 8100:80 -v med_data:/app/data \
#                  -e MED_CLIENT_ID=... -e MED_CLIENT_SECRET=... myelectricaldata
# =============================================================================

# -----------------------------------------------------------------------------
# Front : dépendances puis build statique
# -----------------------------------------------------------------------------
FROM node:20-alpine AS web-deps

WORKDIR /app
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci

FROM node:20-alpine AS web-build

WORKDIR /app
COPY --from=web-deps /app/node_modules ./node_modules
COPY apps/web/package.json apps/web/package-lock.json apps/web/index.html \
     apps/web/vite.config.ts apps/web/tsconfig.json apps/web/tsconfig.node.json \
     apps/web/postcss.config.js apps/web/tailwind.config.js ./
COPY apps/web/public ./public
COPY apps/web/src ./src
RUN npm run build

# -----------------------------------------------------------------------------
# API : dépendances Python
# -----------------------------------------------------------------------------
FROM python:3.12-slim AS api-deps

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends gcc \
    && rm -rf /var/lib/apt/lists/*
COPY apps/api/pyproject.toml apps/api/README.md ./
RUN pip install --no-cache-dir .

# -----------------------------------------------------------------------------
# Image finale : Python + nginx + tini
# -----------------------------------------------------------------------------
FROM python:3.12-slim

RUN apt-get update && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends nginx tini tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && rm -f /etc/nginx/sites-enabled/default \
    && ln -sf /dev/stdout /var/log/nginx/access.log \
    && ln -sf /dev/stderr /var/log/nginx/error.log \
    && rm -rf /usr/share/nginx/html/* \
    && mkdir -p /etc/nginx/api-proxy /app/data

ENV TZ=Europe/Paris \
    PYTHONUNBUFFERED=1 \
    DATABASE_URL=sqlite+aiosqlite:////app/data/myelectricaldata.db
RUN ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone

# API
COPY --from=api-deps /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY --from=api-deps /usr/local/bin /usr/local/bin
WORKDIR /app
COPY apps/api/pyproject.toml apps/api/README.md apps/api/alembic.ini apps/api/entrypoint.sh ./
COPY apps/api/alembic ./alembic
COPY apps/api/migrations ./migrations
COPY apps/api/scripts ./scripts
COPY apps/api/static ./static
COPY apps/api/src ./src

# Front
COPY apps/web/nginx.conf /etc/nginx/conf.d/default.conf
COPY apps/web/runtime-config.sh /runtime-config.sh
COPY --from=web-build /app/dist /usr/share/nginx/html

# Superviseur
COPY apps/client/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh /app/entrypoint.sh /runtime-config.sh

EXPOSE 80

HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1/', timeout=5); u.urlopen('http://127.0.0.1:8000/ping', timeout=5)"]

ENTRYPOINT ["/usr/bin/tini", "--", "/entrypoint.sh"]
