.PHONY: install lint test db-up db-down test-db migrate

# PostgreSQL local (même image que la CI et la production), sur le port 5433 : un PostgreSQL
# installé avec Homebrew peut déjà occuper le 5432.
DB_CONTAINER ?= ta-postgres-test
DB_IMAGE ?= pgvector/pgvector:pg16
DB_PORT ?= 5433
TEST_DATABASE_URL ?= postgresql+psycopg://traffic:traffic-test@127.0.0.1:$(DB_PORT)/traffic_test

install:
	uv sync

lint:
	uv run ruff check . && uv run ruff format --check .

test:
	uv run pytest

# Démarre la base (bases « traffic » pour le développement et « traffic_test » pour les tests).
db-up:
	@docker start $(DB_CONTAINER) >/dev/null 2>&1 || docker run -d --name $(DB_CONTAINER) \
		-e POSTGRES_USER=traffic -e POSTGRES_PASSWORD=traffic-test -e POSTGRES_DB=traffic_test \
		-p 127.0.0.1:$(DB_PORT):5432 $(DB_IMAGE) >/dev/null
	@until docker exec $(DB_CONTAINER) pg_isready -U traffic -d traffic_test >/dev/null 2>&1; do sleep 1; done
	@docker exec $(DB_CONTAINER) psql -U traffic -d traffic_test -tAc \
		"SELECT 1 FROM pg_database WHERE datname = 'traffic'" | grep -q 1 \
		|| docker exec $(DB_CONTAINER) psql -U traffic -d traffic_test -qc "CREATE DATABASE traffic"
	@echo "PostgreSQL prêt sur 127.0.0.1:$(DB_PORT)"

db-down:
	docker stop $(DB_CONTAINER)

# Applique les migrations sur la base de développement (TA_DATABASE_URL).
migrate:
	uv run alembic upgrade head

# Tous les tests, y compris ceux qui demandent PostgreSQL (aucun ne peut être sauté).
test-db: db-up
	TA_TEST_DATABASE_URL=$(TEST_DATABASE_URL) TA_REQUIRE_DB=1 uv run pytest
