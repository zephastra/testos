.PHONY: dev test lint typecheck migrate up down logs

dev:
	uv run uvicorn testos_api.main:app --reload --host 0.0.0.0 --port 8000

test:
	uv run pytest

lint:
	uv run ruff check .

typecheck:
	uv run mypy packages apps drivers testing

migrate:
	uv run alembic upgrade head

up:
	docker compose -f deploy/compose.yaml up --build -d

down:
	docker compose -f deploy/compose.yaml down

logs:
	docker compose -f deploy/compose.yaml logs -f api worker reference-target
