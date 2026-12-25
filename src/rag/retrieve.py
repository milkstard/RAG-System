from __future__ import annotations

from .embeddings import Embedder
from .store import Hit, VectorStore


def retrieve(question: str, store: VectorStore, embedder: Embedder, k: int,
             min_score: float = 0.0, source: str | None = None) -> list[Hit]:
    where = {"source": source} if source else None
    hits = store.query(embedder.embed_query(question), k, where)
    return [h for h in hits if h.score >= min_score]
