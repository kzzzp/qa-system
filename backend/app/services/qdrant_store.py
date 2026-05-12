from __future__ import annotations

import logging

import httpx

from app.core.config import Settings
from app.services.types import DocChunk, RetrievedChunk

logger = logging.getLogger(__name__)


class QdrantStore:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client = httpx.AsyncClient(
            timeout=settings.fetch_timeout_seconds,
            follow_redirects=True,
            trust_env=False,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def recreate_collection(self, vector_size: int) -> None:
        await self._client.delete(self._url(f"/collections/{self.settings.qdrant_collection}"))
        response = await self._client.put(
            self._url(f"/collections/{self.settings.qdrant_collection}"),
            json={"vectors": {"size": vector_size, "distance": "Cosine"}},
        )
        response.raise_for_status()

    async def upsert_chunks(self, chunks: list[DocChunk], vectors: list[list[float]]) -> None:
        for start in range(0, len(chunks), self.settings.upsert_batch_size):
            chunk_batch = chunks[start : start + self.settings.upsert_batch_size]
            vector_batch = vectors[start : start + self.settings.upsert_batch_size]
            points = [
                {
                    "id": chunk.id,
                    "vector": vector,
                    "payload": chunk.to_payload(),
                }
                for chunk, vector in zip(chunk_batch, vector_batch, strict=True)
            ]
            response = await self._client.put(
                self._url(f"/collections/{self.settings.qdrant_collection}/points"),
                params={"wait": "true"},
                json={"points": points},
            )
            response.raise_for_status()

    async def search(self, query_vector: list[float], limit: int) -> list[RetrievedChunk]:
        response = await self._client.post(
            self._url(f"/collections/{self.settings.qdrant_collection}/points/search"),
            json={
                "vector": query_vector,
                "limit": limit,
                "with_payload": True,
            },
        )
        response.raise_for_status()
        items = response.json().get("result", [])

        results: list[RetrievedChunk] = []
        for item in items:
            payload = item.get("payload", {})
            results.append(
                RetrievedChunk(
                    id=str(item["id"]),
                    title=payload.get("title", "FastAPI Documentation"),
                    url=payload.get("url", ""),
                    section=payload.get("section", "FastAPI"),
                    heading_path=payload.get("heading_path", []),
                    content=payload.get("content", ""),
                    score=float(item.get("score", 0.0)),
                )
            )
        return results

    async def keyword_search(self, keywords: list[str], limit: int) -> list[RetrievedChunk]:
        results_by_id: dict[str, RetrievedChunk] = {}

        for keyword in keywords:
            response = await self._client.post(
                self._url(f"/collections/{self.settings.qdrant_collection}/points/scroll"),
                json={
                    "limit": limit,
                    "with_payload": True,
                    "with_vector": False,
                    "filter": {
                        "should": [
                            {"key": "title", "match": {"text": keyword}},
                            {"key": "content", "match": {"text": keyword}},
                        ]
                    },
                },
            )
            response.raise_for_status()
            points = response.json().get("result", {}).get("points", [])

            for point in points:
                payload = point.get("payload", {})
                point_id = str(point["id"])
                if point_id in results_by_id:
                    results_by_id[point_id].score += 0.2
                    continue

                results_by_id[point_id] = RetrievedChunk(
                    id=point_id,
                    title=payload.get("title", "FastAPI Documentation"),
                    url=payload.get("url", ""),
                    section=payload.get("section", "FastAPI"),
                    heading_path=payload.get("heading_path", []),
                    content=payload.get("content", ""),
                    score=0.8,
                )

        return sorted(results_by_id.values(), key=lambda item: item.score, reverse=True)

    async def collection_ready(self) -> bool:
        response = await self._client.get(self._url(f"/collections/{self.settings.qdrant_collection}"))
        return response.status_code == 200

    def _url(self, path: str) -> str:
        return f"{self.settings.qdrant_url.rstrip('/')}/{path.lstrip('/')}"
