# Build context is the repository root (see docker-compose.yml).

# 1) Build the embeddable widget bundle
FROM node:24-alpine AS widget
WORKDIR /widget
COPY frontend/widget/package*.json ./
RUN npm ci
COPY frontend/widget/ ./
RUN npm run build

# 2) API image; serves the widget at /widget/chatbot-widget.js
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DEFAULT_TIMEOUT=60 PIP_RETRIES=10
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
COPY --from=widget /widget/dist /app/frontend/widget/dist
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]
