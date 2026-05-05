set dotenv-load := true

default:
    @just --list

install:
    uv sync --all-extras
    cd frontend && pnpm install

migrate:
    cd backend && uv run alembic upgrade head

migrate-new MSG:
    cd backend && uv run alembic revision --autogenerate -m "{{MSG}}"

test:
    uv run pytest -v

test-e2e:
    uv run pytest -v -m e2e

test-integration:
    COACH_MODE=real uv run pytest -v -m integration

format:
    uv run ruff format backend
    uv run ruff check --fix backend
    cd frontend && pnpm run format

lint:
    uv run ruff check backend
    cd frontend && pnpm run lint

api:
    cd backend && uv run uvicorn app.main:app --reload --port 8000

web:
    cd frontend && pnpm run dev

dev:
    just api &
    just web

sync:
    cd backend && uv run python -m app.garmin.cli sync

bootstrap-mfa:
    bash scripts/bootstrap_garmin_mfa.sh

seed-demo:
    COACH_MODE=fake uv run python scripts/seed_demo.py

export-schema:
    cd backend && uv run python -m app.schemas.export

clean:
    rm -rf runs/* data/*.db data/*.db-*
