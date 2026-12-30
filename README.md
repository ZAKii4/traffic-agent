# Traffic Agent — comptage de véhicules par vision

![CI](https://github.com/ZAKii4/traffic-agent/actions/workflows/ci.yml/badge.svg)

Plateforme d'analyse du trafic routier à partir de vidéos : détection (YOLO26), suivi (ByteTrack) et comptage des véhicules par classe et par sens de circulation.

## Démarrage

Avec Docker (API + interface web, worker, PostgreSQL, Redis) :

```bash
cp .env.example .env    # puis remplir TA_JWT_SECRET (≥ 32 caractères), TA_API_PASSWORD, POSTGRES_PASSWORD
make up                 # télécharge les poids (vérifiés), construit l'image, démarre tout
open http://127.0.0.1:8000        # Interface web moderne
open http://127.0.0.1:8000/docs   # API Swagger
```

Sans Docker, en ligne de commande :

```bash
uv sync
uv run traffic-agent count --video vehicles.mp4 --camera demo-autoroute
```

Les lignes de comptage se configurent dans `configs/cameras.yaml`, en coordonnées relatives (0 à 1).

## Docker

Une seule image (`docker/api.Dockerfile`) sert à l'API (qui embarque l'interface web), au worker
et aux migrations ([ADR 0005](docs/adr/0005-docker-image-unique-poids-montes.md),
[ADR 0008](docs/adr/0008-interface-web-servie-par-fastapi.md)). Elle ne contient aucun poids de
modèle (`models/` est monté en lecture seule) et tourne sans privilèges. Seule l'application
web/API est exposée, sur `127.0.0.1:8000`.

| Commande | Rôle |
| --- | --- |
| `make up` | Construit l'image et démarre tout ; rend la main quand tout est sain |
| `make logs` | Journaux de l'API et du worker |
| `make down` | Arrête tout (les volumes `pgdata`, `redisdata` et `uploads` sont conservés) |

`GET /ready` répond 200 quand le modèle est chargé et que la base et Redis répondent, 503
sinon ; c'est le contrôle de santé de l'image. Dans le conteneur (Mac M4, processeur seul), la
démo donne **10/10**, en 1 min 53 en CLI et 129 s par l'API (13 s hors Docker avec MPS).

## Résultats

| Vidéo | Vérité terrain | Compté | Erreur |
| --- | --- | --- | --- |
| Démo autoroute (21 s, 4K) | 10 | 10 | 0 % |

Ce 10 / 10 est une **référence de non-régression**, pas une mesure de précision : les lignes ont
été placées sur cette même vidéo. La mesure de précision, sur des vidéos jamais vues et avec une
vérité terrain comptée à la main, suit [ce protocole](docs/protocole-precision.md)
(`traffic-agent review-video`, puis `traffic-agent evaluate`).

## API

```bash
make db-up redis-up && make migrate
uv run uvicorn traffic_agent.api.main:app   # documentation : http://127.0.0.1:8000/docs
make worker                                 # dans un autre terminal : traite les vidéos
```

L'API met les vidéos en file (Redis) ; le **worker** (arq) charge le modèle une fois et les
traite une par une ([ADR 0004](docs/adr/0004-file-redis-et-worker-arq.md)).

| Route | Rôle |
| --- | --- |
| `GET /health`, `GET /ready` | Le processus répond ; prêt à traiter (modèle, base, file) |
| `POST /api/v1/auth/token` | Jeton JWT (30 min) |
| `GET /api/v1/cameras`, `GET /api/v1/cameras/{id}` | Caméras configurées et géométrie de leurs lignes (`configs/cameras.yaml`) |
| `POST /api/v1/count/image` | Véhicules sur une image |
| `POST /api/v1/videos` | Envoi d'une vidéo (`camera_id`, `recorded_at` avec fuseau facultatif) : **202** et `job_id`, traitée par le worker |
| `GET /api/v1/jobs`, `GET /api/v1/jobs/{id}` | Historique paginé des jobs (filtres caméra/statut) et détail d'un job (statut, progression, totaux) |
| `GET /api/v1/events`, `GET /api/v1/events/export` | Passages filtrés (caméra, ligne, sens, classe, période `start`/`end`, `job_id`), paginés ou exportés en CSV ; une vidéo envoyée deux fois n'est comptée qu'une fois, sauf `all_runs=true` |
| `GET /api/v1/incidents`, `GET /api/v1/incidents/{id}` | Incidents détectés par le moteur de règles (contre-sens, congestion, pic poids lourds, silence caméra) et champs prêts pour le VLM |
| `GET /api/v1/stats` | Agrégations SQL par classe, sens, ligne, caméra et série temporelle UTC (`bucket=hour` ou `day`) |
| `POST /api/v1/agent/ask` | Assistant IA : statistiques SQL lecture seule, incidents et RAG `pgvector` sur le Code de la Route marocain (Loi 52-05) et la Loi 09-08 |

La vidéo est supprimée après traitement, réussi ou non. Refus : 413 (taille, `TA_MAX_VIDEO_MB`),
415 (format), 422 (caméra inconnue, vidéo illisible ou trop longue, date sans fuseau ou future),
503 avec `Retry-After` si trop de vidéos sont en cours (`TA_MAX_ACTIVE_JOBS`) ou si la file est
injoignable. Si le worker s'arrête brutalement, il passe au redémarrage le job interrompu à
`failed` et supprime sa vidéo.

Essai réel (Mac M4, MPS, API et worker séparés) : la vidéo de démo envoyée par l'API donne les
10 mêmes passages que la CLI, en 13 s pour 538 images ; envoi accepté en 0,2 s et `/health`
toujours sous 2 ms pendant le traitement.

## Interface web

```bash
uv run traffic-agent ui   # ou `make ui` / `.\scripts\dev.ps1 ui` -> http://127.0.0.1:8000
```

Servie directement par FastAPI à la racine (`GET /`, [ADR 0008](docs/adr/0008-interface-web-servie-par-fastapi.md)),
sans dépendance CDN externe : écran de connexion JWT + statut `/ready`, **Tableau de bord**
(KPIs, graphiques interactifs, export CSV), **Analyser** (photo avec boîtes Canvas et vidéo avec
suivi temps réel), **Alertes**, **Assistant IA** (chat + citations Loi 52-05 / 09-08) et
**Caméras** (éditeur de lignes à la souris).

Pour pré-indexer le corpus juridique dans PostgreSQL (`pgvector`) :

```bash
uv run traffic-agent ingest-law
```

Voir aussi [docs/privacy.md](docs/privacy.md) (conformité loi 09-08 / CNDP),
[ADR 0006](docs/adr/0006-agent-ia-pgvector-sql-lecture-seule.md) (Agent IA) et
[ADR 0007](docs/adr/0007-moteur-de-regles-et-contrat-incidents-vlm.md) (règles & incidents).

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

À chaque pull request, la CI lance `ruff` puis pytest avec PostgreSQL et Redis en services
(job `quality`), et construit l'image puis démarre toute l'application jusqu'à `/ready`
(job `docker`) :

- `make lint` : ruff (règles et formatage) ;
- `make test` : 138 tests sans base, sans modèle ni réseau (les 40 tests de base et Redis sont sautés) ;
- `make test-db` : les 178 tests, base et Redis compris ; un test de base sauté est une erreur ;
- `make test-slow` : 5 tests lents hors CI (vraie vidéo, vrais modèles, dont la référence 10/10
  envoyée deux fois par l'API et traitée par le vrai worker).

Sous Windows (PowerShell, sans `make`), `scripts/dev.ps1` fournit les mêmes cibles :
`.\scripts\dev.ps1 check` (lint + `mypy` + tests), `.\scripts\dev.ps1 models` (téléchargement avec
vérification SHA-256), `.\scripts\dev.ps1 test-db` et `.\scripts\dev.ps1 up`. Des crochets
`pre-commit` locaux sont disponibles via `uv run pre-commit install`.

## Auteurs

Zakaria Khamlich et Malak Zaoufy — EMSI, 5e année IA/Data, G1, groupe 9.
