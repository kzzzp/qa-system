from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "FastAPI Docs QA Assistant"
    app_version: str = "0.1.0"
    api_prefix: str = "/api"

    llm_base_url: str = "https://api.deepseek.com"
    llm_api_key: str = ""
    chat_model: str = "deepseek-v4-flash"
    embedding_backend: str = "local_hash"
    embedding_model: str = "local-hash-768"
    local_embedding_dimensions: int = 768
    query_rewrite_enabled: bool = True

    qdrant_url: str = "http://localhost:6333"
    qdrant_collection: str = "fastapi_docs"
    qdrant_top_k: int = 5
    min_search_score: float = 0.14
    use_llm_rerank: bool = False
    rerank_candidate_limit: int = 12
    rrf_k: int = 60

    docs_base_url: str = "https://fastapi.tiangolo.com"
    allowed_doc_prefixes: tuple[str, ...] = ("/tutorial/", "/advanced/", "/deployment/")

    max_chunk_tokens: int = 560
    min_chunk_tokens: int = 220
    overlap_tokens: int = 90

    fetch_timeout_seconds: float = 25.0
    chat_timeout_seconds: float = 60.0
    embed_batch_size: int = 24
    upsert_batch_size: int = 32
    history_message_limit: int = 4
    max_citations: int = 3

    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:4173",
            "http://127.0.0.1:4173",
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
