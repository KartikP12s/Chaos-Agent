API_PORT ?= 8000
WEB_PORT ?= 5173

.PHONY: setup lab api web test build demo down
setup:
	uv sync --locked
	cd frontend && npm ci --cache .npm-cache
lab:
	docker compose up -d --build
api:
	@test -f .env || (umask 077; cp .env.example .env)
	CHAOS_FRONTEND_ORIGIN=http://127.0.0.1:$(WEB_PORT) uv run --locked --env-file .env uvicorn chaos.api:app --app-dir backend --host 127.0.0.1 --port $(API_PORT)
web:
	cd frontend && CHAOS_API_PROXY=http://127.0.0.1:$(API_PORT) npm run dev -- --port $(WEB_PORT)
test:
	uv run pytest -q
build:
	cd frontend && npm run build
demo:
	uv run python scripts/demo.py --approve
down:
	docker compose --profile verification down --remove-orphans

.PHONY: connected-up connected-down connected-check
connected-up:
	docker compose -f examples/connected-shop/compose.yaml up -d --build
connected-down:
	docker compose -f examples/connected-shop/compose.yaml down
connected-check:
	uv run python scripts/test_connected_system.py
