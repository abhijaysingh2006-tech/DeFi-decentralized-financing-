FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml .
COPY risk_engine ./risk_engine
COPY api ./api
COPY alerter ./alerter
COPY demo ./demo
COPY alembic.ini .
COPY alembic ./alembic

RUN pip install --no-cache-dir -e .

EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn api.main:app --host 0.0.0.0 --port 8000"]
