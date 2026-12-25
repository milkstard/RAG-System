from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RAG_", env_file=".env", extra="ignore")

    ollama_host: str = "http://localhost:11434"
    llm_model: str = "gemma4"
    embed_model: str = "embeddinggemma"
    chroma_path: str = "data/chroma"
    collection: str = "documents"
    chunk_size: int = 1000
    chunk_overlap: int = 150
    top_k: int = 5
    min_score: float = 0.0
    temperature: float = 0.1
    num_ctx: int = 8192


@lru_cache
def get_settings() -> Settings:
    return Settings()
