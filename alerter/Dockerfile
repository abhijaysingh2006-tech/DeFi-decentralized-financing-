FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml .
COPY risk_engine ./risk_engine
COPY api ./api
COPY alerter ./alerter
COPY demo ./demo

RUN pip install --no-cache-dir -e .

CMD ["python", "-m", "alerter.main"]
