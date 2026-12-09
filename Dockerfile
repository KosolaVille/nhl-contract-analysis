# One image recipe for every Python service in the uv workspace.
#   docker build --build-arg PACKAGE=nhl-api .
FROM python:3.12-slim

RUN pip install --no-cache-dir "uv>=0.11,<0.12"

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PYTHONUNBUFFERED=1

WORKDIR /app
ARG PACKAGE

COPY pyproject.toml uv.lock README.md ./
COPY libs ./libs
COPY services ./services
COPY db ./db

RUN uv sync --frozen --no-dev --package "${PACKAGE}" \
    && useradd --create-home --uid 10001 app

ENV PATH="/app/.venv/bin:${PATH}" \
    MIGRATIONS_DIR=/app/db/migrations

USER app
