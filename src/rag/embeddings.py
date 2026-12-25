from __future__ import annotations

from typing import Protocol

import ollama


class Embedder(Protocol):
    model: str

    def embed_documents(self, texts: list[str], titles: list[str] | None = None) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


class OllamaEmbedder:
    """EmbeddingGemma wrapper; applies its task prompts."""

    def __init__(self, host: str, model: str, batch_size: int = 32):
        self.client = ollama.Client(host=host)
        self.model = model
        self.batch_size = batch_size

    def _embed(self, inputs: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(inputs), self.batch_size):
            resp = self.client.embed(model=self.model, input=inputs[i : i + self.batch_size])
            out.extend(resp["embeddings"])
        return out

    def embed_documents(self, texts, titles=None):
        titles = titles or ["none"] * len(texts)
        return self._embed([f"title: {t or 'none'} | text: {x}" for t, x in zip(titles, texts)])

    def embed_query(self, text):
        return self._embed([f"task: search result | query: {text}"])[0]
