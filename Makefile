.PHONY: up down logs demo test lint format migrate

up:
	cp -n .env.example .env || true
	docker compose up --build -d

down:
	docker compose down -v

logs:
	docker compose logs -f --tail=100

demo:
	DATA_MODE=demo docker compose up --build -d
	@echo "DeFi Risk Engine running in DEMO MODE at http://localhost:5173"

migrate:
	alembic upgrade head

test:
	pytest -v
	cd indexer && npm test
	cd web && npm test

eval-agent:
	python -m agent.eval

live-check:
	python -m risk_engine.live_check

lint:
	ruff check risk_engine api alerter demo tests
	mypy risk_engine
	cd indexer && npm run lint
	cd web && npm run lint

format:
	ruff format risk_engine api alerter demo tests
	ruff check --fix risk_engine api alerter demo tests
