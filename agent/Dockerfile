FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml .
COPY risk_engine ./risk_engine
COPY api ./api
COPY agent ./agent

RUN pip install --no-cache-dir -e .

EXPOSE 8001
CMD ["uvicorn", "agent.main:app", "--host", "0.0.0.0", "--port", "8001"]
