# syntax=docker/dockerfile:1.7
ARG PYTHON_VERSION=3.15

# ---- dependency builders (venv lives outside /app so the dev bind mount .:/app cannot hide it)
FROM python:${PYTHON_VERSION}-slim AS builder-base
WORKDIR /app
RUN python -m venv /opt/venv
RUN python -m venv /opt/poetry && /opt/poetry/bin/pip install --no-cache-dir poetry==2.2.1
# POETRY_VIRTUALENVS_CREATE=false + VIRTUAL_ENV: install into /opt/venv, not a new venv
ENV POETRY_VIRTUALENVS_CREATE=false VIRTUAL_ENV=/opt/venv
COPY pyproject.toml poetry.lock ./

FROM builder-base AS builder
RUN /opt/poetry/bin/poetry install --only main --no-root --no-interaction

FROM builder-base AS builder-dev
RUN /opt/poetry/bin/poetry install --no-root --no-interaction

# ---- runtime images
FROM python:${PYTHON_VERSION}-slim AS runtime-base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH" PYTHONPATH="/app/src:/app"
RUN useradd --create-home --uid 10001 app
WORKDIR /app

# Production-like image: no dev tools, code baked in.
FROM runtime-base AS runtime
COPY --from=builder --chown=app:app /opt/venv /opt/venv
COPY --chown=app:app . .
USER app
EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000"]

# Development image: dev tools (pytest, ruff, mypy), code comes from the bind mount.
# Used by the `python` compose service to run tests and tools.
FROM runtime-base AS dev
COPY --from=builder-dev --chown=app:app /opt/venv /opt/venv
USER app
CMD ["sleep", "infinity"]
