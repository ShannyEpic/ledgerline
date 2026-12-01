FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY pyproject.toml ./
RUN mkdir app eval && touch app/__init__.py eval/__init__.py \
    && pip install ".[dev]" && rm -rf app eval

COPY . .
RUN pip install --no-deps . && useradd --create-home ledgerline && chown -R ledgerline /app
USER ledgerline

EXPOSE 8000
# The same image runs the API (default) and the worker (`arq app.worker.WorkerSettings`).
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
