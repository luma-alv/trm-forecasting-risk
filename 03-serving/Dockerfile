# API: serves the forecast file written by the batch. Built from the repo root
# (docker-compose.yml), because the uv workspace has one lock file there.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy
ENV PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# the workspace needs every member's pyproject to read the lock; only 03's dependencies install
COPY pyproject.toml uv.lock ./
COPY 01-experimentation/pyproject.toml 01-experimentation/
COPY 02-industrialization/pyproject.toml 02-industrialization/
COPY 03-serving/pyproject.toml 03-serving/
RUN uv sync --frozen --no-dev --package trm-serving --no-install-workspace

COPY configs ./configs
COPY 02-industrialization/src 02-industrialization/src
COPY 03-serving/api.py 03-serving/
RUN uv sync --frozen --no-dev --package trm-serving

EXPOSE 8000

CMD ["uvicorn", "api:app", "--app-dir", "03-serving", "--host", "0.0.0.0", "--port", "8000"]
