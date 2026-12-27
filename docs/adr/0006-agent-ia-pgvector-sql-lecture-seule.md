# ADR 0006 — Agent IA : RAG pgvector intégré, SQL lecture seule et LLM optionnel

- **Statut :** accepté
- **Date :** 27/12/2026
- **Étape :** H (Agent IA)

## Contexte

La plateforme accumule des passages comptés (`crossing_events`), des jobs et des incidents dans
PostgreSQL 16 (déjà déployé sur l'image `pgvector/pgvector:pg16`, [ADR 0002](0002-postgresql-sqlalchemy-alembic.md)).
L'étape H doit permettre à un opérateur d'interroger la plateforme en langage naturel sur ses
statistiques de trafic, ses incidents et les règles du **Code de la Route marocain (Loi n° 52-05)**
ainsi que la **Loi n° 09-08 (CNDP)**, sans dépendre obligatoirement d'une clé API payante pour la
CI ou les démonstrations hors-ligne.

## Décision

- **Recherche vectorielle dans PostgreSQL (`pgvector`) :**
  - Migration Alembic `0003` activant `CREATE EXTENSION IF NOT EXISTS vector` et créant la table
    `law_chunks` (`Vector(384)`, contrainte d'unicité `(code_ref, article)` pour une ingestion
    idempotente).
  - Corpus versionné dans `configs/moroccan_traffic_law.yaml` et commande CLI
    `traffic-agent ingest-law` (plus auto-amorçage à la première question si `law_chunks` est vide).
- **Isolation derrière deux protocoles (`EmbedderLike` et `LlmLike`) :**
  - **Par défaut (zéro dépendance externe) :** `HashEmbedder` (hachage signé de mots, bigrammes et
    trigrammes normalisé L2, dimension 384) + synthèse locale structurée (`provider="local"`).
  - **En production / avec LLM :** `OpenAICompatibleEmbedder` et `OpenAICompatibleLlm` (via
    `httpx`, compatible OpenAI, Ollama, Mistral, Groq, Gemini OpenAI-compat), activés simplement
    par variables `.env` (`TA_AGENT_LLM_BASE_URL`, `TA_AGENT_EMBEDDING_BASE_URL`), avec repli
    automatique sur la synthèse locale si le fournisseur externe est indisponible.
- **Double verrouillage SQL lecture seule (`agent/sql_guard.py`) :**
  1. Validation syntaxique Python (`validate_readonly_sql`) : uniquement `SELECT`/`WITH`, zéro
     requête multiple, blocage des mots-clés d'écriture/administration, liste blanche des 4 tables
     métier (`jobs`, `crossing_events`, `incidents`, `law_chunks`) et `LIMIT` plafonné.
  2. Exécution dans une sous-transaction PostgreSQL forcée à `SET LOCAL TRANSACTION READ ONLY` avec
     `SET LOCAL statement_timeout = '<ms>'` (et possibilité de brancher un compte PostgreSQL dédié
     lecture seule via `TA_AGENT_DATABASE_URL`).
- **Exposition :** route `POST /api/v1/agent/ask` (protégée JWT) et onglet « Assistant IA » dans
  Streamlit.

## Alternatives écartées

- **Base vectorielle dédiée (Qdrant, Chroma, Milvus) :** un service de plus à opérer et sauvegarder
  alors que `pgvector` est déjà dans l'image PostgreSQL du projet.
- **Framework d'agents lourd (LangChain / CrewAI) :** nombreuses dépendances transitives, typage
  fragile avec `mypy --strict` et comportements implicites difficiles à auditer en soutenance.
- **Dépendance obligatoire à un LLM cloud ou à `sentence-transformers` :** casserait la CI sans
  secrets et alourdirait l'image Docker de plusieurs centaines de Mo supplémentaires.

## Conséquences

- **Reproductibilité et CI :** toute la chaîne (`pgvector`, garde-fou SQL, API et évaluation RAG)
  est testée sur un vrai PostgreSQL 16 à chaque commit ; le banc `tests/db/test_agent_eval.py`
  obtient **6/6 en Recall@3** sur les 6 catégories juridiques marocaines avec `HashEmbedder`.
- **Évolutivité :** passer à un modèle d'embeddings dense (Ollama `nomic-embed-text` ou OpenAI)
  demande uniquement de configurer `.env` et de relancer `traffic-agent ingest-law` (et d'adapter
  la dimension si différente de 384).
- **Limite connue :** en mode local (`HashEmbedder`), la recherche est lexicale/sous-lexicale et
  peut manquer des reformulations très éloignées du vocabulaire du corpus ; un LLM + embeddings
  denses améliorent la reformulation en production.
