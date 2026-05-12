import asyncio
import math

from app.core.config import Settings
from app.services.llm_client import OpenAICompatibleClient


def test_local_hash_embeddings_are_deterministic() -> None:
    settings = Settings(
        llm_api_key="",
        embedding_backend="local_hash",
        local_embedding_dimensions=64,
    )
    client = OpenAICompatibleClient(settings)

    async def run_test() -> None:
        vectors = await client.embed_texts(["fastapi dependency", "fastapi dependency"])
        assert len(vectors) == 2
        assert len(vectors[0]) == 64
        assert vectors[0] == vectors[1]
        norm = math.sqrt(sum(value * value for value in vectors[0]))
        assert math.isclose(norm, 1.0, rel_tol=1e-6)
        await client.aclose()

    asyncio.run(run_test())


def test_local_hash_query_rewrite_skips_english_input() -> None:
    settings = Settings(
        llm_api_key="",
        embedding_backend="local_hash",
    )
    client = OpenAICompatibleClient(settings)

    async def run_test() -> None:
        rewritten = await client.prepare_retrieval_query("What does Depends do in FastAPI?")
        assert rewritten == "What does Depends do in FastAPI?"
        await client.aclose()

    asyncio.run(run_test())
