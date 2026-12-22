# Traffic Agent — comptage de véhicules par vision

![CI](https://github.com/ZAKii4/traffic-agent/actions/workflows/ci.yml/badge.svg)

Plateforme d'analyse du trafic routier à partir de vidéos : détection (YOLO26), suivi (ByteTrack) et comptage des véhicules par classe et par sens de circulation.

## Démarrage

```bash
uv sync
uv run traffic-agent count --video vehicles.mp4 --camera demo-autoroute
```

Les lignes de comptage se configurent dans `configs/cameras.yaml`, en coordonnées relatives (0 à 1).

## Résultats

| Vidéo | Vérité terrain | Compté | Erreur |
| --- | --- | --- | --- |
| Démo autoroute (21 s, 4K) | 10 | 10 | 0 % |

Ce 10 / 10 est une **référence de non-régression**, pas une mesure de précision : les lignes ont
été placées sur cette même vidéo.

## API

```bash
make db-up && make migrate
uv run uvicorn traffic_agent.api.main:app   # documentation : http://127.0.0.1:8000/docs
```

| Route | Rôle |
| --- | --- |
| `POST /api/v1/auth/token` | Jeton JWT (30 min) |
| `POST /api/v1/count/image` | Véhicules sur une image |
| `POST /api/v1/videos` | Envoi d'une vidéo (`camera_id`, `recorded_at` avec fuseau facultatif) : **202** et `job_id`, traitement en arrière-plan |
| `GET /api/v1/jobs/{id}` | Statut (`pending`, `running`, `done`, `failed`), progression, totaux par ligne, sens et classe |
| `GET /api/v1/events` | Passages filtrés (caméra, ligne, sens, classe, période `start`/`end`, `job_id`) et paginés ; une vidéo envoyée deux fois n'est comptée qu'une fois, sauf `all_runs=true` |

La vidéo est supprimée après traitement, réussi ou non. Refus : 413 (taille, `TA_MAX_VIDEO_MB`),
415 (format), 422 (caméra inconnue, vidéo illisible ou trop longue, date sans fuseau ou future),
503 avec `Retry-After` si trop de vidéos sont en cours (`TA_MAX_ACTIVE_JOBS`).

Essai réel (Mac M4, MPS) : la vidéo de démo envoyée par l'API donne les 10 mêmes passages que la
CLI, en 13 s pour 538 images ; l'API répond pendant le traitement.

## Base de données

PostgreSQL 16 (image `pgvector/pgvector:pg16`), SQLAlchemy 2 et migrations Alembic
([ADR 0002](docs/adr/0002-postgresql-sqlalchemy-alembic.md)). Il faut Docker.

```bash
make db-up     # démarre PostgreSQL sur 127.0.0.1:5433
make migrate   # applique les migrations (TA_DATABASE_URL)
```

## Images floutées pour l'annotation

Les visages et les plaques sont floutés avant qu'une image soit écrite (loi 09-08) :
modèles YOLO de visages et de plaques, plus un filet de sécurité sur le bas des véhicules
proches ([ADR 0003](docs/adr/0003-floutage-yolo-et-filet-de-securite.md)).

```bash
make models    # télécharge les poids de floutage (ONNX) et vérifie leur empreinte
uv run traffic-agent extract --input-dir data/raw_videos --output data/frames --every 2
```

Chaque vidéo donne un dossier avec ses images, un `manifest.csv` (zones floutées par image) et
une planche `apercu.jpg` pour contrôler le floutage à l'œil. Les vidéos de test vont dans un
autre dossier (`make extract` le fait) : elles ne servent jamais à l'entraînement.

## Qualité

À chaque pull request, la CI lance `ruff` puis pytest avec un service PostgreSQL :

- `make lint` : ruff (règles et formatage) ;
- `make test` : 115 tests sans base, sans modèle ni réseau (les 32 tests de base sont sautés) ;
- `make test-db` : les 147 tests, base comprise ; un test de base sauté est une erreur ;
- `make test-slow` : 4 tests lents hors CI (vraie vidéo, vrais modèles, dont la référence 10/10
  envoyée deux fois par l'API).

## Auteurs

Zakaria Khamlich et Malak Zaoufy — EMSI, 5e année IA/Data, G1, groupe 9.
