# Build context is the repository root.

# 1) Build the embeddable widget bundle
FROM node:26.14-alpine AS widget
WORKDIR /widget
COPY frontend/widget/package*.json ./
RUN npm ci
COPY frontend/widget/ ./
RUN npm run build

# 2) Production API + Worker image (non-root, no dev/test deps)
FROM python:3.12.8-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DEFAULT_TIMEOUT=60 \
    PIP_RETRIES=10

RUN groupadd --system appuser && useradd --system --gid appuser --create-home appuser
WORKDIR /app/backend

COPY backend/requirements.txt ./
RUN grep -v '^pytest' requirements.txt > requirements.prod.txt \
    && pip install --no-cache-dir -r requirements.prod.txt \
    && rm -f requirements.prod.txt

COPY backend/alembic.ini ./
COPY backend/app ./app
COPY backend/migrations ./migrations
COPY backend/scripts ./scripts
COPY --from=widget /widget/dist /app/frontend/widget/dist

RUN chown -R appuser:appuser /app
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3)"]

CMD ["sh", "-c", "gunicorn app.main:app -k uvicorn.workers.UvicornWorker -w ${WEB_CONCURRENCY:-4} -b 0.0.0.0:8000 --forwarded-allow-ips=\"${TRUSTED_PROXY_IPS_CSV:-172.16.0.0/12,10.0.0.0/8}\""]
