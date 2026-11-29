FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.12.5 /uv /usr/local/bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PYTHON_DOWNLOADS=0 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache

COPY src ./src
COPY data ./data
# Keep the source layout so the existing dataset path resolves to /app/data.
RUN uv sync --locked --no-dev --no-cache \
    && useradd --create-home --uid 10001 app

USER app
EXPOSE 8000

CMD ["python", "-m", "uvicorn", "backslash_backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
