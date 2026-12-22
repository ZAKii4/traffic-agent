# ADR 0002 : PostgreSQL 16, SQLAlchemy 2 synchrone et Alembic

- **Statut :** accepté
- **Date :** 22/12/2026 (plan validé le 30/11/2026)

## Contexte

Jusqu'à l'étape B2, l'API ne garde rien : chaque comptage est perdu après la réponse. Les étapes
suivantes ont besoin d'une base : jobs de traitement vidéo et passages (B4, B5), statistiques
pour l'agent (H), incidents (I) et recherche vectorielle sur les articles de loi (H, pgvector).
Le même code doit tourner sur le Mac, dans la CI et sur la VM de production.

## Décision

- **PostgreSQL 16**, image `pgvector/pgvector:pg16`, partout : en local (conteneur Docker sur le
  port 5433), dans la CI (service GitHub Actions) et en production (Docker Compose, étape D).
- **SQLAlchemy 2.x en mode synchrone** avec le pilote **psycopg 3**.
- **Alembic** pour les migrations, écrites et relues à la main.
- Paramètre unique `TA_DATABASE_URL`.
- Tests de base marqués `db`, exécutés seulement si `TA_TEST_DATABASE_URL` est défini. En CI,
  `TA_REQUIRE_DB=1` transforme un saut en échec, pour qu'aucun test de base ne soit ignoré sans
  que cela se voie.

## Alternatives

- **SQLite.** Plus simple en test, mais sans pgvector, sans `timestamptz` et avec un SQL
  différent de la production. Écarté pour avoir un seul moteur.
- **SQLAlchemy asynchrone (asyncpg).** Pas de gain attendu : le goulot est l'inférence du modèle,
  qui tourne déjà dans un pool de threads. Complexité supplémentaire (sessions, tests).
- **SQLModel.** Moins de contrôle sur les index composites et les contraintes.

## Conséquences

- Les tests de base demandent Docker en local (`make db-up`, puis `make test-db`). Les tests
  unitaires restent sans base, sans modèle et sans réseau.
- Les migrations sont versionnées : tout changement de schéma passe par une révision Alembic.
- Un utilisateur PostgreSQL en lecture seule sera ajouté pour l'agent (étape H) ; en attendant,
  un seul utilisateur.
- `occurred_at` est en `timestamptz` (UTC) et peut être nul quand l'heure d'enregistrement de la
  vidéo est inconnue (décision B du 30/11).
