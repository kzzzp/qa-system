from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime, timezone
from time import perf_counter

from app.core.config import Settings
from app.models.schemas import ChatRequest, ChatResponse, Citation, HealthResponse, IndexResult
from app.services.chunking import TitleAwareChunker
from app.services.docs_loader import FastAPIDocsLoader
from app.services.llm_client import NO_ANSWER_TEXT, OpenAICompatibleClient
from app.services.qdrant_store import QdrantStore

logger = logging.getLogger(__name__)


class RAGService:
    def __init__(
        self,
        settings: Settings,
        docs_loader: FastAPIDocsLoader,
        chunker: TitleAwareChunker,
        llm_client: OpenAICompatibleClient,
        vector_store: QdrantStore,
    ) -> None:
        self.settings = settings
        self.docs_loader = docs_loader
        self.chunker = chunker
        self.llm_client = llm_client
        self.vector_store = vector_store
        self._index_lock = asyncio.Lock()

    async def aclose(self) -> None:
        await self.docs_loader.aclose()
        await self.llm_client.aclose()
        await self.vector_store.aclose()

    async def health(self) -> HealthResponse:
        indexed = False
        try:
            indexed = await self.vector_store.collection_ready()
        except Exception:
            logger.exception("Failed to check Qdrant collection status")

        return HealthResponse(
            status="ok",
            collection=self.settings.qdrant_collection,
            has_api_key=bool(self.settings.llm_api_key),
            indexed=indexed,
        )

    async def build_index(self) -> IndexResult:
        async with self._index_lock:
            logger.info("Starting FastAPI documentation indexing")
            pages = await self.docs_loader.fetch_documents()
            chunks = self.chunker.chunk_pages(pages)

            if not pages:
                raise RuntimeError("No FastAPI documentation pages were fetched.")
            if not chunks:
                raise RuntimeError("No chunks were produced from the fetched documentation.")

            embeddings = await self.llm_client.embed_texts([chunk.embedding_text for chunk in chunks])
            await self.vector_store.recreate_collection(len(embeddings[0]))
            await self.vector_store.upsert_chunks(chunks, embeddings)

            logger.info("Indexed %s documents into %s chunks", len(pages), len(chunks))
            return IndexResult(
                documents=len(pages),
                chunks=len(chunks),
                updated_at=datetime.now(timezone.utc),
            )

    async def answer_question(self, payload: ChatRequest) -> ChatResponse:
        question = payload.question.strip()
        if not question:
            raise RuntimeError("Question cannot be empty.")

        started_at = perf_counter()
        small_talk_answer = _small_talk_answer(question)
        if small_talk_answer:
            return ChatResponse(
                answer=small_talk_answer,
                citations=[],
                no_answer=False,
                latency_ms=int((perf_counter() - started_at) * 1000),
            )

        retrieval_query = await self.llm_client.prepare_retrieval_query(question)
        query_vector = (await self.llm_client.embed_texts([retrieval_query]))[0]
        vector_limit = max(self.settings.qdrant_top_k * 8, 30)
        vector_results = await self.vector_store.search(query_vector, vector_limit)
        keyword_results = await self.vector_store.keyword_search(
            _extract_keywords(f"{question} {retrieval_query}"),
            limit=self.settings.qdrant_top_k,
        )
        merged_question = f"{question} {retrieval_query}"
        retrieved = await _merge_and_rerank(
            question=merged_question,
            vector_results=vector_results,
            keyword_results=keyword_results,
            limit=self.settings.qdrant_top_k,
            settings=self.settings,
            llm_client=self.llm_client,
        )

        citations = [
            Citation(
                title=item.title,
                url=item.url,
                section=item.section_label,
                snippet=item.snippet,
                score=round(item.score, 4),
            )
            for item in retrieved[: self.settings.max_citations]
        ]

        if not retrieved or retrieved[0].score < self.settings.min_search_score:
            return ChatResponse(
                answer=NO_ANSWER_TEXT,
                citations=citations,
                no_answer=True,
                latency_ms=int((perf_counter() - started_at) * 1000),
            )

        logger.info(
            "Retrieved %s chunks for retrieval query '%s' with top score %.4f",
            len(retrieved),
            retrieval_query,
            retrieved[0].score,
        )

        answer = await self.llm_client.chat_answer(
            question=question,
            history=payload.history,
            contexts=[
                {
                    "title": item.title,
                    "section": item.section_label,
                    "url": item.url,
                    "content": item.content,
                }
                for item in retrieved
            ],
        )

        no_answer = answer.strip() == NO_ANSWER_TEXT
        return ChatResponse(
            answer=NO_ANSWER_TEXT if no_answer else answer,
            citations=citations,
            no_answer=no_answer,
            latency_ms=int((perf_counter() - started_at) * 1000),
        )

    async def answer_question_stream(self, payload: ChatRequest):
        """Stream the answer via Server-Sent Events.

        Yields SSE-formatted strings:
          event: citations  — structured citation list
          data: {"token":"..."}  — one LLM token
          event: no_answer  — evidence insufficient
          event: done       — final latency + token count
          event: error      — error message
        """
        question = payload.question.strip()
        if not question:
            yield _sse_event("error", {"message": "Question cannot be empty."})
            return

        started_at = perf_counter()
        try:
            small_talk_answer = _small_talk_answer(question)
            if small_talk_answer:
                yield _sse_event("citations", {"citations": []})
                yield _sse_data({"token": small_talk_answer})
                yield _sse_event("done", {
                    "latency_ms": int((perf_counter() - started_at) * 1000),
                    "token_count": 1,
                })
                return

            retrieval_query = await self.llm_client.prepare_retrieval_query(question)
            query_vector = (await self.llm_client.embed_texts([retrieval_query]))[0]
            vector_limit = max(self.settings.qdrant_top_k * 8, 30)
            vector_results = await self.vector_store.search(query_vector, vector_limit)
            keyword_results = await self.vector_store.keyword_search(
                _extract_keywords(f"{question} {retrieval_query}"),
                limit=self.settings.qdrant_top_k,
            )
            merged_question = f"{question} {retrieval_query}"
            retrieved = await _merge_and_rerank(
                question=merged_question,
                vector_results=vector_results,
                keyword_results=keyword_results,
                limit=self.settings.qdrant_top_k,
                settings=self.settings,
                llm_client=self.llm_client,
            )

            citations = [
                Citation(
                    title=item.title,
                    url=item.url,
                    section=item.section_label,
                    snippet=item.snippet,
                    score=round(item.score, 4),
                )
                for item in retrieved[: self.settings.max_citations]
            ]

            yield _sse_event("citations", {
                "citations": [c.model_dump() for c in citations],
            })

            if not retrieved or retrieved[0].score < self.settings.min_search_score:
                yield _sse_event("no_answer", {"message": NO_ANSWER_TEXT})
                yield _sse_event("done", {
                    "latency_ms": int((perf_counter() - started_at) * 1000),
                    "token_count": 0,
                })
                return

            logger.info(
                "Streaming answer — retrieved %s chunks for query '%s' with top score %.4f",
                len(retrieved),
                retrieval_query,
                retrieved[0].score,
            )

            token_count = 0
            async for token in self.llm_client.chat_answer_stream(
                question=question,
                history=payload.history,
                contexts=[
                    {
                        "title": item.title,
                        "section": item.section_label,
                        "url": item.url,
                        "content": item.content,
                    }
                    for item in retrieved
                ],
            ):
                yield _sse_data({"token": token})
                token_count += 1

            yield _sse_event("done", {
                "latency_ms": int((perf_counter() - started_at) * 1000),
                "token_count": token_count,
            })

        except Exception as exc:
            logger.exception("Streaming chat failed")
            yield _sse_event("error", {"message": str(exc)})


STOPWORDS = {
    "about", "also", "and", "any", "are", "can", "does", "fastapi",
    "for", "from", "have", "how", "into", "not", "that",
    "the", "their", "them", "then", "there", "these", "they",
    "this", "use", "used", "using", "very", "was", "way", "were",
    "what", "when", "where", "which", "will", "with", "would",
    "your",
}


def _small_talk_answer(question: str) -> str | None:
    normalized = re.sub(r"[\s!！?？。,.，、~～]+", "", question.strip().lower())
    greetings = {
        "你好",
        "您好",
        "你好呀",
        "您好呀",
        "hello",
        "hi",
        "hey",
        "嗨",
        "哈喽",
        "在吗",
        "在不在",
    }
    thanks = {
        "谢谢",
        "谢了",
        "感谢",
        "thanks",
        "thankyou",
    }

    if normalized in greetings:
        return "你好！请直接问一个 FastAPI 官方文档相关的问题，比如 Depends、CORS、response_model 或部署。"
    if normalized in thanks:
        return "不客气！如果还想查 FastAPI 官方文档里的概念、用法或部署问题，可以继续问我。"
    return None


def _extract_keywords(text: str) -> list[str]:
    raw_tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", text.lower())
    seen: set[str] = set()
    keywords: list[str] = []
    for token in raw_tokens:
        if token in STOPWORDS or token in seen:
            continue
        seen.add(token)
        keywords.append(token)
    return keywords[:10]


def _reciprocal_rank_fusion(
    vector_results: list,
    keyword_results: list,
    k: int = 60,
) -> dict[str, float]:
    """Merge two ranked lists via Reciprocal Rank Fusion (RRF).

    RRF is a well-established method for hybrid search that combines ranks
    instead of raw scores, avoiding the calibration problem between different
    scoring functions.  See: Cormack et al., SIGIR 2009.
    """
    rrf: dict[str, float] = {}
    for rank, item in enumerate(vector_results, start=1):
        rrf[item.id] = rrf.get(item.id, 0) + 1.0 / (k + rank)
    for rank, item in enumerate(keyword_results, start=1):
        rrf[item.id] = rrf.get(item.id, 0) + 1.0 / (k + rank)
    return rrf


async def _merge_and_rerank(
    question: str,
    vector_results: list,
    keyword_results: list,
    limit: int,
    *,
    settings,
    llm_client,
) -> list:
    """Hybrid merge with RRF candidate selection + LLM pointwise rerank.

    RRF provides a principled way to merge heterogeneous result lists without
    score calibration.  The merged pool is then re-scored by keyword overlap
    (for threshold compatibility), and optionally by LLM pointwise relevance.
    """
    rrf = _reciprocal_rank_fusion(vector_results, keyword_results, k=settings.rrf_k)

    id_to_item: dict[str, object] = {}
    for item in vector_results:
        id_to_item[item.id] = item
    for item in keyword_results:
        if item.id not in id_to_item:
            id_to_item[item.id] = item

    # Compute keyword-aware base scores (compatible with min_search_score threshold)
    keywords = set(_extract_keywords(question))
    for item in id_to_item.values():
        haystack = f"{item.title} {item.section_label} {item.content}".lower()
        overlap = sum(1 for kw in keywords if kw in haystack)
        title_overlap = sum(1 for kw in keywords if kw in item.title.lower())
        item.score = item.score + overlap * 0.20 + title_overlap * 0.40

    # Sort candidates by RRF, take top for LLM rerank
    sorted_by_rrf = sorted(rrf.items(), key=lambda kv: kv[1], reverse=True)
    candidate_limit = min(settings.rerank_candidate_limit, len(sorted_by_rrf))
    top_ids = [chunk_id for chunk_id, _ in sorted_by_rrf[:candidate_limit]]

    if settings.use_llm_rerank and len(top_ids) > 1:
        try:
            candidate_chunks = [
                {"content": id_to_item[chunk_id].embedding_text}
                for chunk_id in top_ids
            ]
            llm_scores = await llm_client.rerank_chunks(question, candidate_chunks)
            for chunk_id, score in zip(top_ids, llm_scores):
                id_to_item[chunk_id].score = round(score, 4)
        except Exception:
            logger.exception("LLM rerank failed, falling back to keyword-aware scores")

    # Build result list sorted by final score
    retrieved: list = []
    for chunk_id in top_ids:
        item = id_to_item.get(chunk_id)
        if item is None:
            continue
        retrieved.append(item)

    retrieved.sort(key=lambda item: item.score, reverse=True)
    return retrieved[:limit]


def _sse_event(event: str, payload: dict) -> str:
    """Format a Server-Sent Event with a named event type."""
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _sse_data(payload: dict) -> str:
    """Format a Server-Sent Event with the default 'message' type."""
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
