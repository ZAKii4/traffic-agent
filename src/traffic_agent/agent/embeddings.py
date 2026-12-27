"""Calcul d'embeddings pour la recherche vectorielle pgvector (étape H).

Le reste du code ne dépend que du protocole `EmbedderLike` :
- `HashEmbedder` (défaut local) : déterministe, sans clé API ni réseau, fondé sur les mots et
  n-grammes de caractères normalisés L2 ;
- `OpenAICompatibleEmbedder` : compatible OpenAI, Ollama (`/v1/embeddings`), Mistral, etc.
"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from typing import Protocol

import httpx

EMBEDDING_DIM = 384

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    {
        "le", "la", "les", "un", "une", "des", "du", "de", "d", "et", "ou", "en",
        "dans", "sur", "pour", "par", "avec", "sans", "au", "aux", "ce", "cet",
        "cette", "ces", "qui", "que", "quoi", "dont", "est", "sont", "a", "ont",
        "il", "elle", "ils", "elles", "on", "nous", "vous", "ne", "pas", "plus",
        "se", "son", "sa", "ses", "leur", "leurs", "tout", "tous", "toute",
        "toutes", "etre", "avoir", "faire", "dit", "quelle", "quelles", "quel",
        "quels", "comment", "combien",
    }
)  # fmt: skip


class EmbedderLike(Protocol):
    """Contrat minimal d'un encodeur de texte vers un vecteur flottant."""

    dim: int

    def embed(self, text: str) -> list[float]: ...


def normalize_text(text: str) -> str:
    """Minuscules et suppression des accents pour rapprocher les variantes lexicales."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _features(text: str) -> list[tuple[str, float]]:
    norm = normalize_text(text)
    tokens = [tok for tok in _TOKEN_RE.findall(norm) if len(tok) >= 2 and tok not in _STOPWORDS]
    feats: list[tuple[str, float]] = []
    for tok in tokens:
        feats.append((f"w:{tok}", 2.0))
        if len(tok) >= 5:
            feats.append((f"p:{tok[:5]}", 1.2))
        padded = f"<{tok}>"
        for i in range(len(padded) - 2):
            feats.append((f"g:{padded[i : i + 3]}", 0.5))
    for a, b in zip(tokens, tokens[1:], strict=False):
        feats.append((f"b:{a}_{b}", 1.5))
    return feats


class HashEmbedder:
    """Embedder local déterministe (feature hashing signé + normalisation L2)."""

    def __init__(self, dim: int = EMBEDDING_DIM) -> None:
        self.dim = dim

    def embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for feat, weight in _features(text):
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign * weight
        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0.0:
            vec[0] = 1.0
            return vec
        return [v / norm for v in vec]


class OpenAICompatibleEmbedder:
    """Embedder HTTP compatible `/v1/embeddings` (OpenAI, Ollama, OpenRouter, etc.)."""

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None = None,
        dim: int = EMBEDDING_DIM,
        timeout: float = 15.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.dim = dim
        self._timeout = timeout
        self._http_client = http_client

    def embed(self, text: str) -> list[float]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {"model": self.model, "input": text}
        if self._http_client is not None:
            r = self._http_client.post("/embeddings", json=payload, headers=headers)
        else:
            with httpx.Client(base_url=self.base_url, timeout=self._timeout) as client:
                r = client.post("/embeddings", json=payload, headers=headers)
        r.raise_for_status()
        data = r.json()["data"][0]["embedding"]
        values = [float(x) for x in data]
        if len(values) != self.dim:
            raise ValueError(
                f"Dimension d'embedding inattendue : {len(values)} (attendu {self.dim})"
            )
        return values
