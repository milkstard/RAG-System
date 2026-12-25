from __future__ import annotations

from .config import Settings, get_settings
from .embeddings import OllamaEmbedder
from .llm import OllamaLLM
from .store import VectorStore


def get_store(s: Settings | None = None) -> VectorStore:
    s = s or get_settings()
    return VectorStore(s.chroma_path, s.collection, s.embed_model)


def get_embedder(s: Settings | None = None) -> OllamaEmbedder:
    s = s or get_settings()
    return OllamaEmbedder(s.ollama_host, s.embed_model)


def get_llm(s: Settings | None = None) -> OllamaLLM:
    s = s or get_settings()
    return OllamaLLM(s.ollama_host, s.llm_model, s.temperature, s.num_ctx)
