# Multi-stage single-origin build for Outwall (FastAPI + built Web PWA + Typst)

FROM node:24-alpine AS web-builder
WORKDIR /build/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
ARG TARGETARCH
ARG TYPST_VERSION=0.13.1

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TYPST_FONT_PATHS=/usr/share/fonts \
    OUTWALL_STATIC_DIR=/app/static \
    OUTWALL_SEED_FILE=/app/backend/seed/defaults.json \
    OUTWALL_TAILOR_OUTPUT_DIR=/app/data/resumes \
    OUTWALL_BACKUP_DIR=/app/backups \
    OUTWALL_DATABASE_URL=sqlite+pysqlite:////app/data/outwall.db

WORKDIR /app

RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      ca-certificates \
      curl \
      fonts-liberation \
      xz-utils \
    && case "${TARGETARCH:-amd64}" in \
         amd64) TYPST_ARCH="x86_64-unknown-linux-musl" ;; \
         arm64) TYPST_ARCH="aarch64-unknown-linux-musl" ;; \
         *) echo "Unsupported arch: ${TARGETARCH}" && exit 1 ;; \
       esac \
    && curl -fsSL "https://github.com/typst/typst/releases/download/v${TYPST_VERSION}/typst-${TYPST_ARCH}.tar.xz" \
       -o /tmp/typst.tar.xz \
    && tar -xJf /tmp/typst.tar.xz -C /tmp \
    && mv "/tmp/typst-${TYPST_ARCH}/typst" /usr/local/bin/typst \
    && chmod +x /usr/local/bin/typst \
    && rm -rf /tmp/typst* /var/lib/apt/lists/*

COPY backend/ /app/backend/
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -e /app/backend

COPY --from=web-builder /build/web/dist /app/static

RUN mkdir -p /app/data /app/backups \
    && printf '#!/bin/sh\nset -e\nalembic -c /app/backend/alembic.ini upgrade head\nexec uvicorn outwall.main:app --host 0.0.0.0 --port 8000 --workers 1\n' > /app/entrypoint.sh \
    && chmod +x /app/entrypoint.sh

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)" || exit 1

ENTRYPOINT ["/app/entrypoint.sh"]
