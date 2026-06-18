# ─────────────────────────────────────────────────────────────────────────────
# ATVDS Makefile
# Targets: make up | make down | make test | make lint | make build | make clean
# ─────────────────────────────────────────────────────────────────────────────

.PHONY: up down build restart logs test test-unit test-integration test-frontend \
        lint lint-backend lint-frontend format migrate models help

# ── Environment ───────────────────────────────────────────────────────────────
COMPOSE        := docker compose
COMPOSE_FILE   := docker-compose.yml
BACKEND_SVC    := api
WORKER_SVC     := worker
FRONTEND_SVC   := frontend

# ── Docker Compose helpers ────────────────────────────────────────────────────

## up: Start all services (build if necessary)
up:
	$(COMPOSE) -f $(COMPOSE_FILE) up --build -d
	@echo "✅  ATVDS stack is up. Dashboard → http://localhost:3000  API → http://localhost:8000/docs"

## down: Stop and remove containers (keep volumes)
down:
	$(COMPOSE) -f $(COMPOSE_FILE) down

## build: Rebuild all Docker images without starting
build:
	$(COMPOSE) -f $(COMPOSE_FILE) build

## restart: Restart a specific service (make restart SVC=worker)
restart:
	$(COMPOSE) -f $(COMPOSE_FILE) restart $(SVC)

## logs: Tail logs for all services (make logs SVC=api for a single service)
logs:
ifdef SVC
	$(COMPOSE) -f $(COMPOSE_FILE) logs -f $(SVC)
else
	$(COMPOSE) -f $(COMPOSE_FILE) logs -f
endif

# ── Testing ───────────────────────────────────────────────────────────────────

## test: Run all tests (unit + property-based + frontend)
test: test-unit test-frontend

## test-unit: Run backend unit + property-based tests (Hypothesis)
test-unit:
	$(COMPOSE) -f $(COMPOSE_FILE) run --rm $(BACKEND_SVC) \
		pytest tests/unit/ --hypothesis-seed=0 -q --tb=short -p no:warnings

## test-integration: Run full integration test suite (requires running stack)
test-integration:
	$(COMPOSE) -f $(COMPOSE_FILE) run --rm $(BACKEND_SVC) \
		pytest tests/integration/ -q --tb=short

## test-frontend: Run Vitest component tests and Playwright E2E tests
test-frontend:
	$(COMPOSE) -f $(COMPOSE_FILE) run --rm $(FRONTEND_SVC) \
		sh -c "npx vitest run && npx playwright test"

# ── Linting & Formatting ──────────────────────────────────────────────────────

## lint: Run all linters (backend + frontend)
lint: lint-backend lint-frontend

## lint-backend: Run Ruff linter and mypy type checker on backend
lint-backend:
	$(COMPOSE) -f $(COMPOSE_FILE) run --rm $(BACKEND_SVC) \
		sh -c "ruff check backend/ && mypy backend/ --ignore-missing-imports"

## lint-frontend: Run ESLint on frontend TypeScript sources
lint-frontend:
	$(COMPOSE) -f $(COMPOSE_FILE) run --rm $(FRONTEND_SVC) \
		npx eslint frontend/src --ext .ts,.tsx --max-warnings 0

## format: Auto-format backend (Ruff + Black) and frontend (Prettier)
format:
	$(COMPOSE) -f $(COMPOSE_FILE) run --rm $(BACKEND_SVC) \
		sh -c "ruff check --fix backend/ && black backend/"
	$(COMPOSE) -f $(COMPOSE_FILE) run --rm $(FRONTEND_SVC) \
		npx prettier --write "frontend/src/**/*.{ts,tsx,css}"

# ── Database ──────────────────────────────────────────────────────────────────

## migrate: Run Alembic migrations to head
migrate:
	$(COMPOSE) -f $(COMPOSE_FILE) run --rm $(BACKEND_SVC) \
		alembic upgrade head

## migrate-create: Create a new Alembic migration (make migrate-create MSG="add column")
migrate-create:
	$(COMPOSE) -f $(COMPOSE_FILE) run --rm $(BACKEND_SVC) \
		alembic revision --autogenerate -m "$(MSG)"

# ── Model weights ─────────────────────────────────────────────────────────────

## models: Download all model weights into ./models/
models:
	bash scripts/download_models.sh

# ── Cleanup ───────────────────────────────────────────────────────────────────

## clean: Remove containers, volumes, and local build artefacts
clean:
	$(COMPOSE) -f $(COMPOSE_FILE) down -v --remove-orphans
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true
	rm -rf frontend/.next frontend/out

# ── Help ──────────────────────────────────────────────────────────────────────

## help: Print this help message
help:
	@grep -E '^##' $(MAKEFILE_LIST) | sed 's/## //' | column -t -s ':'
