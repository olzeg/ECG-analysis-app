# Samodzielny obraz modułu R_PEAKS (niezależne wdrożenie, np. Azure Container Apps).
# Budowanie z GŁÓWNEGO folderu repo:
#   docker build -f modules/R_PEAKS/Dockerfile -t r-peaks:0.1.0 .
# Uruchomienie API (POST /analyze, GET /health, GET /version):
#   docker run --rm -p 8002:8000 r-peaks:0.1.0
# Uruchomienie jako worker Celery (tak jak w docker-compose):
#   docker run --rm -e REDIS_URL=redis://host:6379/0 r-peaks:0.1.0 \
#       celery -A modules.R_PEAKS.celery_app worker -Q r_peaks_queue --loglevel=info

FROM python:3.12-slim-bookworm AS builder
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app PATH="/app/.venv/bin:$PATH"
WORKDIR /app
RUN useradd --create-home --uid 10001 appuser
COPY --from=builder /app/.venv /app/.venv
COPY shared/ ./shared/
COPY modules/R_PEAKS/ ./modules/R_PEAKS/
USER appuser
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')" || exit 1
CMD ["uvicorn", "modules.R_PEAKS.api:app", "--host", "0.0.0.0", "--port", "8000"]
