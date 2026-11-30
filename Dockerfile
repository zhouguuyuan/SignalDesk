FROM node:22-bookworm-slim AS renderer
WORKDIR /app/renderer
COPY renderer/package*.json ./
RUN npm ci --omit=dev
COPY renderer/ ./

FROM python:3.12-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.12.23 /uv /uvx /usr/local/bin/
COPY --from=renderer /usr/local/bin/node /usr/local/bin/node
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-noto-cjk libreoffice-impress poppler-utils && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY backend/ backend/
COPY alembic/ alembic/
COPY alembic.ini ./
COPY config/ config/
COPY --from=renderer /app/renderer renderer/
RUN useradd --uid 10001 --create-home app && mkdir -p /app/storage /app/config /app/instance && chown -R app:app /app
USER app
ENV SIGNALDESK_STORAGE_DIR=/app/storage
ENV SIGNALDESK_INSTANCE_DIR=/app/instance
EXPOSE 8188
CMD ["uv", "run", "--no-sync", "uvicorn", "backend.api.main:app", "--host", "0.0.0.0", "--port", "8188"]
