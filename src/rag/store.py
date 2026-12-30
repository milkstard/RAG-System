from __future__ import annotations

from dataclasses import dataclass

import chromadb

from .chunking import Chunk


@dataclass
class Hit:
    id: str
    text: str
    metadata: dict
    score: float


class VectorStore:
    def __init__(self, path: str, collection: str, embed_model: str):
        self.client = chromadb.PersistentClient(path=path)
        self.collection_name = collection
        self.embed_model = embed_model
        self.col = self.client.get_or_create_collection(
            collection, metadata={"hnsw:space": "cosine", "embed_model": embed_model}
        )
        stored = (self.col.metadata or {}).get("embed_model")
        if stored and stored != embed_model:
            raise RuntimeError(
                f"Collection was built with embed model '{stored}', not '{embed_model}'. "
                "Run `rag reset --yes` and re-ingest."
            )

    def upsert(self, chunks: list[Chunk], embeddings: list[list[float]]) -> None:
        if not chunks:
            return
        self.col.upsert(
            ids=[c.id for c in chunks],
            documents=[c.text for c in chunks],
            embeddings=embeddings,
            metadatas=[c.metadata for c in chunks],
        )

    def query(self, embedding: list[float], k: int, where: dict | None = None) -> list[Hit]:
        if self.col.count() == 0:
            return []
        res = self.col.query(
            query_embeddings=[embedding], n_results=k, where=where,
            include=["documents", "metadatas", "distances"],
        )
        return [
            Hit(i, d, m, 1 - dist)
            for i, d, m, dist in zip(
                res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0]
            )
        ]

    def source_hash(self, source: str) -> str | None:
        res = self.col.get(where={"source": source}, limit=1, include=["metadatas"])
        return res["metadatas"][0].get("content_hash") if res["ids"] else None

    def source_chunks(self, source: str) -> list[tuple[str, dict]]:
        """The (text, metadata) of every chunk of `source`, in reading order."""
        res = self.col.get(where={"source": source}, include=["documents", "metadatas"])
        return sorted(
            zip(res["documents"], res["metadatas"]),
            key=lambda c: (c[1].get("page", 0), c[1].get("chunk_index", 0)),
        )

    def delete_source(self, source: str) -> None:
        self.col.delete(where={"source": source})

    def list_sources(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for m in self.col.get(include=["metadatas"])["metadatas"]:
            counts[m["source"]] = counts.get(m["source"], 0) + 1
        return counts

    def count(self) -> int:
        return self.col.count()

    def reset(self) -> None:
        self.client.delete_collection(self.collection_name)
        self.col = self.client.get_or_create_collection(
            self.collection_name,
            metadata={"hnsw:space": "cosine", "embed_model": self.embed_model},
        )
