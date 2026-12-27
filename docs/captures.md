# Captures pour le rapport

## Étape A : hygiène
- [ ] Liste des exécutions CI : échec sur `main` du 18/11, puis succès du 30/11
- [ ] PR #6 avec le check `quality` vert
- [ ] Règle de protection de `main` (Settings → Branches)
- [ ] Sortie de `make lint && make test` (28 tests, couverture)
- [ ] Sortie du comptage de référence (10 franchissements)

## API existante
- [ ] Swagger (`/docs`)

## Étape B : API et persistance
- [ ] Réponse d'erreur RFC 9457 avec `X-Request-ID`
- [ ] Réponse 429 avec `Retry-After` après 5 connexions ratées
- [ ] Journaux JSON du serveur
- [ ] Swagger : erreurs documentées de la route de connexion
- [ ] B3 : `docker ps` montrant le conteneur `pgvector/pgvector:pg16` sur `127.0.0.1:5433`
- [ ] B3 : sortie de `make migrate` (« Running upgrade -> 0001 ») puis `\dt` dans `psql`
- [ ] B3 : sortie de `make test-db` (72 tests, couverture de `storage/` à 100 %)
- [ ] B3 : job CI avec le service PostgreSQL et l'étape « Tests (base comprise…) » verte
- [ ] B3 : PR #12 fusionnée
- [ ] B4 : Swagger, routes `/api/v1/videos` et `/api/v1/jobs/{id}` avec leurs erreurs
- [ ] B4 : réponse 202 avec en-tête `Location`, puis `GET /jobs/{id}` en cours (`running`, pourcentage) et terminé (`done`, 10 passages)
- [ ] B4 : réponse 503 avec `Retry-After` quand la file est pleine
- [ ] B4 : sortie de `make test-slow` (référence 10/10 par l'API, deux envois)
- [ ] B5 : Swagger, `GET /api/v1/events` avec ses paramètres
- [ ] B5 : réponse de `/events` (10 passages) puis avec `all_runs=true` (20) après deux envois de la démo

## Étape G : données
- [ ] Planche `apercu.jpg` d'une vidéo de rue (visages et bas des véhicules floutés)
- [ ] Planche `apercu.jpg` d'une vidéo de Lissasfa (nuit, dossier `data/frames_test`)
- [ ] Sortie de `make extract` (images et zones floutées par vidéo)
- [ ] Extrait de `manifest.csv`
- [ ] Sortie de `make test-slow` (3 tests)

## Étape C : worker et file
- [ ] Deux terminaux : `uvicorn` et `make worker` (journal « worker_pret »)
- [ ] Envoi d'une vidéo (202 immédiat) puis progression lue pendant que le worker traite
- [ ] Journal du worker après un arrêt brutal (`jobs_interrompus: 1`) et job `failed` avec son message
- [ ] CI : services PostgreSQL et Redis, étape de tests verte

## Étape D : Docker
- [ ] `make up` : les cinq services, dont `api` et `worker` en `healthy` (`docker compose ps`)
- [ ] `curl http://127.0.0.1:8000/ready` : `{"status":"ready", …}` ; puis `docker compose stop redis` → 503
- [ ] Comptage de la démo dans le conteneur : les 10 lignes et « Total : 10 franchissements »
- [ ] Swagger servi par le conteneur, avec `/ready` dans la section « supervision »
- [ ] CI : jobs `quality` et `docker` verts

## Étape F : interface Streamlit
- [ ] Barre latérale Streamlit : badges `/ready` verts (modèle, PostgreSQL, Redis) et connexion JWT
- [ ] Onglet « Comptage image » : image originale et image annotée côte à côte avec totaux par classe
- [ ] Onglet « Vidéos & Jobs » : envoi de vidéo, suivi de progression et historique des jobs
- [ ] Onglet « Statistiques & CSV » : KPIs, courbes temporelles / répartition par classe et export CSV
- [ ] Onglet « Caméras & Lignes » : éditeur visuel de lignes et bloc YAML généré
- [ ] `docker compose ps` montrant le service `ui` en `healthy` sur `127.0.0.1:8501`

## Étape I-1 : moteur de règles & incidents
- [ ] Migration Alembic `0002` appliquée (`incidents` dans `\dt`) et test d'alignement modèles/migrations vert
- [ ] Swagger : routes `GET /api/v1/incidents` et `GET /api/v1/incidents/{id}`
- [ ] Onglet « Alertes & Incidents » dans Streamlit : KPIs par sévérité, tableau filtrable et inspection JSON d'un incident

## Étape H : agent IA (RAG pgvector + SQL lecture seule)
- [ ] Sortie de `uv run traffic-agent ingest-law` et `\dt` montrant `law_chunks` (extension `vector` active)
- [ ] Swagger : `POST /api/v1/agent/ask` avec réponse sourcée (chiffres + articles Loi 52-05 / 09-08)
- [ ] Onglet « Assistant IA » dans Streamlit : question mixte trafic + contre-sens + références réglementaires dépliées
