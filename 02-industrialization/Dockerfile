# Daily batch: downloads the TRM and the FRED drivers, simulates the next business days and writes
# 00-data/processed/daily_forecast.json. Built from the repo root (docker-compose.yml), because the
# uv workspace has one lock file there.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy
ENV PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# the workspace needs every member's pyproject to read the lock; only 02's dependencies install
COPY pyproject.toml uv.lock ./
COPY 01-experimentation/pyproject.toml 01-experimentation/
COPY 02-industrialization/pyproject.toml 02-industrialization/
COPY 03-serving/pyproject.toml 03-serving/
RUN uv sync --frozen --no-dev --package trm-forecasting-risk --no-install-workspace

COPY configs ./configs
COPY 02-industrialization/src 02-industrialization/src
RUN uv sync --frozen --no-dev --package trm-forecasting-risk

# FRED_API_KEY comes from the environment (docker-compose env_file), never from the image
CMD ["python", "-m", "trm_forecast.pipeline.daily_run", "--every-day"]
