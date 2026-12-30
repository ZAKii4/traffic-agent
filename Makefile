.PHONY: install lint typecheck test db-up db-down redis-up redis-down test-db migrate models test-slow extract worker ui \
	docker-build up down logs

# PostgreSQL local (même image que la CI et la production), sur le port 5433 : un PostgreSQL
# installé avec Homebrew peut déjà occuper le 5432.
DB_CONTAINER ?= ta-postgres-test
DB_IMAGE ?= pgvector/pgvector:pg16
DB_PORT ?= 5433
TEST_DATABASE_URL ?= postgresql+psycopg://traffic:traffic-test@127.0.0.1:$(DB_PORT)/traffic_test

# Redis local (file des jobs) sur le port 6380 ; base 0 pour le développement, 15 pour les tests.
REDIS_CONTAINER ?= ta-redis
REDIS_IMAGE ?= redis:7-alpine
REDIS_PORT ?= 6380
TEST_REDIS_URL ?= redis://127.0.0.1:$(REDIS_PORT)/15
TEST_ENV = TA_TEST_DATABASE_URL=$(TEST_DATABASE_URL) TA_TEST_REDIS_URL=$(TEST_REDIS_URL) TA_REQUIRE_DB=1

install:
	uv sync

lint:
	uv run ruff check . && uv run ruff format --check .

# Vérification de types stricte du code de production (aussi en CI).
typecheck:
	uv run mypy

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

redis-up:
	@docker start $(REDIS_CONTAINER) >/dev/null 2>&1 || docker run -d --name $(REDIS_CONTAINER) \
		-p 127.0.0.1:$(REDIS_PORT):6379 $(REDIS_IMAGE) >/dev/null
	@until docker exec $(REDIS_CONTAINER) redis-cli ping >/dev/null 2>&1; do sleep 1; done
	@echo "Redis prêt sur 127.0.0.1:$(REDIS_PORT)"

redis-down:
	docker stop $(REDIS_CONTAINER)

# Worker : charge le modèle une fois et traite les vidéos mises en file par l'API.
worker:
	uv run arq traffic_agent.worker.WorkerSettings

# Interface web moderne + API (étape F) sur http://127.0.0.1:8000.
ui:
	uv run traffic-agent ui

# Applique les migrations sur la base de développement (TA_DATABASE_URL).
migrate:
	uv run alembic upgrade head

# Tous les tests, y compris ceux qui demandent PostgreSQL et Redis (aucun ne peut être sauté).
test-db: db-up redis-up
	$(TEST_ENV) uv run pytest

# Poids du floutage (hors Git), vérifiés par leur empreinte SHA-256.
FACE_URL := https://huggingface.co/AdamCodd/YOLOv11n-face-detection/resolve/main/model.onnx
FACE_SHA256 := 2dfe14171f5b76a05f9bcf0dac7f94b7bff4416b1f29eff7c9ef5830f51c5719
PLATE_URL := https://huggingface.co/morsetechlab/yolov11-license-plate-detection/resolve/main/license-plate-finetune-v1n.onnx
PLATE_SHA256 := 693133a1db97a3ba1e90068986f80afb72c3fcddb681e57181a89a9a3dc351d6

# Détecteur de véhicules (monté en lecture seule dans les conteneurs, jamais dans l'image).
YOLO_URL := https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo26n.pt
YOLO_SHA256 := 9b09cc8bf347f0fc8a5f7657480587f25db09b34bf33b0652110fb03a8ad4fef

models: models/face.onnx models/plate.onnx models/yolo26n.pt

models/yolo26n.pt:
	@mkdir -p models && curl -fsSL -o $@.tmp $(YOLO_URL)
	@echo "$(YOLO_SHA256)  $@.tmp" | shasum -a 256 -c - >/dev/null && mv $@.tmp $@ && echo "$@ vérifié"

models/face.onnx:
	@mkdir -p models && curl -fsSL -o $@.tmp $(FACE_URL)
	@echo "$(FACE_SHA256)  $@.tmp" | shasum -a 256 -c - >/dev/null && mv $@.tmp $@ && echo "$@ vérifié"

models/plate.onnx:
	@mkdir -p models && curl -fsSL -o $@.tmp $(PLATE_URL)
	@echo "$(PLATE_SHA256)  $@.tmp" | shasum -a 256 -c - >/dev/null && mv $@.tmp $@ && echo "$@ vérifié"

# Tests lents : vraie vidéo, vrais modèles, vraie base (exclus de `make test`).
test-slow: db-up redis-up
	$(TEST_ENV) uv run pytest -m slow --no-cov

# Images floutées pour l'annotation. Les vidéos de test vont dans un dossier séparé :
# elles ne doivent jamais servir à l'entraînement.
extract: models
	uv run traffic-agent extract --input-dir data/raw_videos --output data/frames
	uv run traffic-agent extract --input-dir data/test_maroc --output data/frames_test

# Application complète dans Docker (API, worker, PostgreSQL, Redis) : voir docker-compose.yml.
docker-build:
	docker compose build

up: models
	docker compose up -d --build --wait
	@echo "Interface web : http://127.0.0.1:$${TA_API_PORT:-8000}"
	@echo "API Swagger   : http://127.0.0.1:$${TA_API_PORT:-8000}/docs"

down:
	docker compose down

logs:
	docker compose logs -f api worker
