# Image unique de l'application : l'API (commande par défaut), le worker et les migrations
# (commandes remplacées dans docker-compose.yml). Aucun poids de modèle dans l'image :
# le dossier models/ est monté en lecture seule (ADR 0005).

# --- Étape 1 : environnement Python construit avec uv ---------------------------------
FROM python:3.12-slim-bookworm AS builder

# uv épinglé sur la version utilisée en local (pas `latest`) : constructions reproductibles.
COPY --from=ghcr.io/astral-sh/uv:0.10.7 /uv /bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

WORKDIR /app

# Dépendances d'abord (couche mise en cache tant que uv.lock ne change pas), sans le projet.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-dev --no-install-project

# Puis le projet lui-même, installé comme un paquet (pas en mode éditable).
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable

# --- Étape 2 : image d'exécution, sans uv ni code source ---------------------------------
FROM python:3.12-slim-bookworm AS runtime

# OpenCV (paquet opencv-python) a besoin de libGL et de GLib.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Utilisateur sans privilèges.
RUN useradd --system --uid 10001 --create-home --shell /usr/sbin/nologin app

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY configs ./configs
COPY alembic.ini ./
COPY migrations ./migrations

# Dossier des vidéos envoyées (volume partagé API / worker) : il doit appartenir à `app`
# pour que le volume nommé hérite de ces droits à sa création.
RUN mkdir -p /app/data/uploads /app/models && chown -R app:app /app/data

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    YOLO_CONFIG_DIR=/tmp/ultralytics \
    MPLCONFIGDIR=/tmp/matplotlib \
    TA_MODEL_WEIGHTS=models/yolo26n.pt \
    TA_DEVICE=cpu

USER app
EXPOSE 8000

# Sain = prêt à traiter (modèle chargé, base et file joignables), pas seulement « répond ».
HEALTHCHECK --interval=15s --timeout=5s --start-period=120s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready', timeout=4)"]

CMD ["uvicorn", "traffic_agent.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
