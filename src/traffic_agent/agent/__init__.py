"""Agent IA : RAG Code de la Route marocain (pgvector) et requêtes SQL lecture seule."""

from traffic_agent.agent.embeddings import (
    EMBEDDING_DIM,
    EmbedderLike,
    HashEmbedder,
    OpenAICompatibleEmbedder,
)
from traffic_agent.agent.law_store import (
    DEFAULT_LAW_CORPUS,
    LawArticle,
    LawMatch,
    ingest_law_corpus,
    load_law_corpus,
    search_law_chunks,
)
from traffic_agent.agent.llm import LlmLike, OpenAICompatibleLlm, build_embedder, build_llm
from traffic_agent.agent.orchestrator import AgentAnswer, Intent, ask_agent, classify_intent
from traffic_agent.agent.sql_guard import (
    SqlSafetyError,
    execute_readonly_query,
    validate_readonly_sql,
)

__all__ = [
    "DEFAULT_LAW_CORPUS",
    "EMBEDDING_DIM",
    "AgentAnswer",
    "EmbedderLike",
    "HashEmbedder",
    "Intent",
    "LawArticle",
    "LawMatch",
    "LlmLike",
    "OpenAICompatibleEmbedder",
    "OpenAICompatibleLlm",
    "SqlSafetyError",
    "ask_agent",
    "build_embedder",
    "build_llm",
    "classify_intent",
    "execute_readonly_query",
    "ingest_law_corpus",
    "load_law_corpus",
    "search_law_chunks",
    "validate_readonly_sql",
]
