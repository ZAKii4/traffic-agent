# ADR 0005 — Docker : une image pour l'API et le worker, poids montés, `/ready`

- **Statut :** accepté (23/12/2026)
- **Étape :** D (Docker)

## Contexte

L'énoncé exige Docker, et la feuille de route demande que `docker compose up` démarre toute
l'application sur une machine vierge, avec le comptage de la démo à 10/10 dans le conteneur
(processeur seul). Il faut faire tourner cinq choses : l'API, le worker, les migrations,
PostgreSQL et Redis.

## Décision

- **Une seule image** (`docker/api.Dockerfile`) pour l'API (commande par défaut), le worker
  (`arq …`) et les migrations (`alembic upgrade head`) : même code et mêmes dépendances, une
  seule construction (environ 2,8 Go, dont 1,8 Go d'environnement Python, torch surtout).
- **Deux étapes :** uv installe les dépendances (couche mise en cache tant que `uv.lock` ne
  change pas) puis le projet, non éditable ; l'image finale ne contient ni uv ni code source.
  uv est **épinglé** (0.10.7, la version locale) plutôt que `latest` : une construction refaite
  dans six mois doit donner le même résultat.
- **Aucun poids de modèle dans l'image.** `models/` est monté en lecture seule ;
  `make models` télécharge `yolo26n.pt` et vérifie son SHA-256. Changer de modèle ne demande pas
  de reconstruire, et l'image publiée (étape E) ne redistribue pas les poids.
- **Utilisateur sans privilèges** (uid 10001). Le dossier des vidéos appartient à cet
  utilisateur, et le volume nommé `uploads` hérite de ces droits.
- **Migrations dans un service à part** (`migrate`) exécuté une fois : l'API et le worker
  attendent sa réussite (`service_completed_successfully`). Lancer les migrations au démarrage de
  l'API les ferait tourner en double avec plusieurs instances.
- **`/health` et `/ready` distincts.** `/health` : le processus répond. `/ready` : le modèle est
  chargé, la base et Redis répondent (délai de 3 s chacun, 503 sinon, sans détail de connexion).
  Le `HEALTHCHECK` de l'image vise `/ready` ; le worker utilise `arq --check`.
- **Exposition minimale :** seule l'API publie un port, sur `127.0.0.1` ; PostgreSQL et Redis ne
  sont joignables que sur le réseau interne de Compose. Mot de passe de la base dans `.env`
  (`POSTGRES_PASSWORD`), obligatoire.
- **`.dockerignore` en liste blanche :** seuls les fichiers nécessaires entrent dans le contexte de
  construction ; `.env`, `data/`, vidéos et poids ne peuvent pas s'y glisser par oubli.
- **Redis persistant** (`appendonly`) : un job en attente survit à un redémarrage de Redis.

## Alternatives écartées

- **Deux images (API, worker) :** aucune dépendance propre à l'une ou l'autre ; deux fois plus de
  construction et de stockage pour rien.
- **Poids copiés dans l'image :** image autonome, mais plus lourde, reconstruite à chaque changement
  de modèle, et redistribution des poids à chaque publication.
- **Migrations au démarrage de l'API :** plus simple, mais concurrentes avec plusieurs instances.
- **Image de base `uv` (Debian + uv) :** pratique, mais l'image finale embarquerait uv ; une image
  `python:3.12-slim` dans les deux étapes garde le même chemin vers Python.

## Conséquences

- Mesuré sur le Mac M4 (conteneur Linux arm64, processeur seul) : la démo prend 1 min 53 en CLI
  et 129 s par l'API, contre 13 s avec MPS hors Docker (Docker Desktop n'accède pas au GPU du
  Mac). Le résultat est identique (10/10). Pour aller plus vite en production : plusieurs workers,
  `stride` > 1, imgsz 640 (à mesurer à l'étape G) ou une machine avec GPU NVIDIA.
- La première construction télécharge torch (plusieurs centaines de Mo) ; prévoir au moins 10 Go
  libres pour Docker.
- L'interface Streamlit (étape F) rejoindra le même `docker-compose.yml`.
- Derrière Caddy (étape J), uvicorn devra faire confiance aux en-têtes du proxy
  (`--forwarded-allow-ips`), sinon la limite de débit sera commune à tous les clients.
