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
- `make test` : 92 tests sans base, sans modèle ni réseau (les 11 tests de base sont sautés) ;
- `make test-db` : les 103 tests, base comprise ; un test de base sauté est une erreur ;
- `make test-slow` : 3 tests lents (vraie vidéo, vrais modèles de floutage), hors CI.

## Auteurs

Zakaria Khamlich et Malak Zaoufy — EMSI, 5e année IA/Data, G1, groupe 9.
