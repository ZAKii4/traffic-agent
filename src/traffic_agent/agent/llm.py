"""Adaptateur LLM optionnel (protocole `LlmLike`) et fabriques pour l'Agent IA."""

from __future__ import annotations

from typing import Protocol

import httpx

from traffic_agent.agent.embeddings import (
    EMBEDDING_DIM,
    EmbedderLike,
    HashEmbedder,
    OpenAICompatibleEmbedder,
)
from traffic_agent.settings import AgentSettings


class LlmLike(Protocol):
    """Contrat minimal d'un LLM pour synthétiser une réponse à partir des faits vérifiés."""

    provider_name: str

    def complete(self, system_prompt: str, user_prompt: str) -> str: ...


class OpenAICompatibleLlm:
    """Client HTTP compatible `/chat/completions` (OpenAI, Gemini compat, Mistral, Ollama)."""

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout: float = 30.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.provider_name = model
        self._timeout = timeout
        self._http_client = http_client

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {
            "model": self.model,
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if self._http_client is not None:
            r = self._http_client.post("/chat/completions", json=payload, headers=headers)
        else:
            with httpx.Client(base_url=self.base_url, timeout=self._timeout) as client:
                r = client.post("/chat/completions", json=payload, headers=headers)
        r.raise_for_status()
        content = r.json()["choices"][0]["message"]["content"]
        return str(content).strip()


def build_embedder(settings: AgentSettings) -> EmbedderLike:
    """Retourne un embedder OpenAI-compatible si configuré, sinon `HashEmbedder` local."""
    if settings.agent_embedding_base_url:
        api_key = (
            settings.agent_embedding_api_key.get_secret_value()
            if settings.agent_embedding_api_key
            else None
        )
        return OpenAICompatibleEmbedder(
            base_url=settings.agent_embedding_base_url,
            model=settings.agent_embedding_model,
            api_key=api_key,
            dim=EMBEDDING_DIM,
        )
    return HashEmbedder(dim=EMBEDDING_DIM)


def build_llm(settings: AgentSettings) -> LlmLike | None:
    """Retourne un client LLM si `TA_AGENT_LLM_BASE_URL` est défini, sinon None (mode local)."""
    if not settings.agent_llm_base_url:
        return None
    api_key = settings.agent_llm_api_key.get_secret_value() if settings.agent_llm_api_key else None
    return OpenAICompatibleLlm(
        base_url=settings.agent_llm_base_url,
        model=settings.agent_llm_model,
        api_key=api_key,
    )
