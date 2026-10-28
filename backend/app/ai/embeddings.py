"""Text embeddings for semantic (pgvector) search.

`Embedder.name` is stored next to every chunk vector, so switching model never mixes incompatible
vectors: chunks embedded by another model are ignored by vector search until
`python -m scripts.reindex_embeddings` re-embeds them.
"""

import hashlib
import math
from abc import ABC, abstractmethod

from openai import OpenAI

from app.core.config import settings

BATCH_SIZE = 100


class Embedder(ABC):
    name: str = "base"

    def __init__(self, dimensions: int):
        self.dimensions = dimensions
        # Vector matches below this cosine similarity are dropped; scales differ per model.
        self.min_similarity = settings.vector_min_similarity

    @abstractmethod
    def _embed_batch(self, texts: list[str]) -> list[list[float]]: ...

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), BATCH_SIZE):
            vectors.extend(self._embed_batch(texts[start : start + BATCH_SIZE]))
        for v in vectors:
            if len(v) != self.dimensions:
                raise ValueError(
                    f"{self.name} returned {len(v)}-dim vectors but EMBEDDING_DIMENSIONS={self.dimensions}; "
                    "change the setting and add a migration that resizes knowledge_chunks.embedding."
                )
        return vectors

    def embed_one(self, text: str) -> list[float]:
        return self.embed([text])[0]


class OpenAIEmbedder(Embedder):
    """OpenAI, or any OpenAI-compatible /embeddings endpoint (Ollama, vLLM, LiteLLM...)."""

    def __init__(self, dimensions: int):
        super().__init__(dimensions)
        self.model = settings.embedding_model
        self.name = f"openai:{self.model}"
        self.client = OpenAI(
            api_key=settings.embedding_api_key or settings.openai_api_key,
            base_url=settings.embedding_base_url or settings.openai_base_url,
        )

    def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        kwargs: dict = {"model": self.model, "input": [t.replace("\n", " ") for t in texts]}
        # text-embedding-3-* can shorten vectors to fit the column; other models have a fixed size.
        if self.model.startswith("text-embedding-3"):
            kwargs["dimensions"] = self.dimensions
        response = self.client.embeddings.create(**kwargs)
        return [item.embedding for item in sorted(response.data, key=lambda d: d.index)]


class HashEmbedder(Embedder):
    """Offline stand-in: signed feature hashing of stemmed words.

    Only lexical (no real semantics), but deterministic and free, so vector search works in
    development and tests without an API key, the same way the mock LLM does.
    """

    name = "hash-v1"

    def __init__(self, dimensions: int):
        super().__init__(dimensions)
        self.min_similarity = 0.08  # word-overlap scores are low against long chunks

    def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        from app.ai.knowledge import tokenize  # local import: knowledge imports this module

        vectors = []
        for text in texts:
            v = [0.0] * self.dimensions
            for token in tokenize(text):
                digest = hashlib.blake2b(token.encode(), digest_size=8).digest()
                index = int.from_bytes(digest[:4], "little") % self.dimensions
                v[index] += 1.0 if digest[4] & 1 else -1.0
            norm = math.sqrt(sum(x * x for x in v)) or 1.0
            vectors.append([x / norm for x in v])
        return vectors


EMBEDDERS: dict[str, type[Embedder]] = {
    "openai": OpenAIEmbedder,
    "hash": HashEmbedder,
}


def resolve_embedder_name() -> str | None:
    name = settings.embedding_provider
    if name == "none":
        return None
    if name == "openai" and not (settings.embedding_api_key or settings.openai_api_key):
        return "hash"
    return name if name in EMBEDDERS else "hash"


def get_embedder() -> Embedder | None:
    """The configured embedder, or None when semantic search is disabled (EMBEDDING_PROVIDER=none)."""
    name = resolve_embedder_name()
    return EMBEDDERS[name](settings.embedding_dimensions) if name else None
