import math

from fastapi.testclient import TestClient

from app.main import create_app
from app.models.schemas import ChatRequest
from app.services.chunking import TitleAwareChunker
from app.services.docs_loader import FastAPIDocsLoader
from app.services.llm_client import NO_ANSWER_TEXT
from app.services.rag_service import RAGService
from app.services.types import DocChunk, DocumentBlock, DocumentPage, RetrievedChunk


class FakeDocsLoader(FastAPIDocsLoader):
    def __init__(self) -> None:  # type: ignore[super-init-not-called]
        pass

    async def fetch_documents(self) -> list[DocumentPage]:
        return [
            DocumentPage(
                title="Tutorial - User Guide",
                url="https://fastapi.tiangolo.com/tutorial/dependencies/",
                section="Tutorial",
                blocks=[
                    DocumentBlock(
                        ["Dependencies"],
                        "text",
                        "Dependencies let you share logic across multiple path operations using Depends.",
                    ),
                    DocumentBlock(
                        ["Dependencies"],
                        "text",
                        "You can declare reusable functions and pass them with Depends in parameters.",
                    ),
                ],
            ),
            DocumentPage(
                title="Deployment",
                url="https://fastapi.tiangolo.com/deployment/concepts/",
                section="Deployment",
                blocks=[
                    DocumentBlock(
                        ["Concepts"],
                        "text",
                        "Deployment involves process management, restarts, replication, and resource usage.",
                    ),
                ],
            ),
        ]

    async def aclose(self) -> None:
        return None


class FakeLLMClient:
    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self._vectorize(text) for text in texts]

    async def prepare_retrieval_query(self, question: str) -> str:
        return question

    async def chat_answer(self, question: str, history, contexts) -> str:
        lowered = question.lower()
        if "flask" in lowered or not contexts:
            return NO_ANSWER_TEXT
        if "depend" in lowered:
            return "FastAPI 的依赖注入允许你通过 `Depends` 复用共享逻辑。"
        return "FastAPI 部署时需要关注进程、重启和资源利用。"

    async def aclose(self) -> None:
        return None

    def _vectorize(self, text: str) -> list[float]:
        lowered = text.lower()
        return [
            float(lowered.count("depend")),
            float(lowered.count("deploy")),
            float(lowered.count("process")),
            float(lowered.count("restart")),
            float(len(lowered) % 17 + 1),
        ]


class InMemoryVectorStore:
    def __init__(self) -> None:
        self._rows: list[tuple[DocChunk, list[float]]] = []

    async def recreate_collection(self, vector_size: int) -> None:
        self._rows = []

    async def upsert_chunks(self, chunks: list[DocChunk], vectors: list[list[float]]) -> None:
        self._rows = list(zip(chunks, vectors))

    async def search(self, query_vector: list[float], limit: int) -> list[RetrievedChunk]:
        ranked = sorted(
            (
                (
                    self._cosine_similarity(query_vector, vector),
                    chunk,
                )
                for chunk, vector in self._rows
            ),
            key=lambda item: item[0],
            reverse=True,
        )

        return [
            RetrievedChunk(
                id=chunk.id,
                title=chunk.title,
                url=chunk.url,
                section=chunk.section,
                heading_path=chunk.heading_path,
                content=chunk.content,
                score=score,
            )
            for score, chunk in ranked[:limit]
        ]

    async def keyword_search(self, keywords: list[str], limit: int) -> list[RetrievedChunk]:
        matches: list[RetrievedChunk] = []
        for chunk, _vector in self._rows:
            haystack = f"{chunk.title} {chunk.section_label} {chunk.content}".lower()
            score = sum(1 for keyword in keywords if keyword.lower() in haystack)
            if score <= 0:
                continue
            matches.append(
                RetrievedChunk(
                    id=chunk.id,
                    title=chunk.title,
                    url=chunk.url,
                    section=chunk.section,
                    heading_path=chunk.heading_path,
                    content=chunk.content,
                    score=float(score),
                )
            )

        return sorted(matches, key=lambda item: item.score, reverse=True)[:limit]

    async def collection_ready(self) -> bool:
        return bool(self._rows)

    async def aclose(self) -> None:
        return None

    def _cosine_similarity(self, a: list[float], b: list[float]) -> float:
        dot = sum(left * right for left, right in zip(a, b))
        norm_a = math.sqrt(sum(value * value for value in a))
        norm_b = math.sqrt(sum(value * value for value in b))
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return dot / (norm_a * norm_b)


def build_test_app():
    app = create_app()
    return app


def test_index_and_chat_flow() -> None:
    app = build_test_app()
    with TestClient(app) as client:
        settings = client.app.state.settings.model_copy(update={"llm_api_key": "test-key", "min_search_score": 0.6})
        client.app.state.settings = settings
        client.app.state.rag_service = RAGService(
            settings=settings,
            docs_loader=FakeDocsLoader(),
            chunker=TitleAwareChunker(settings),
            llm_client=FakeLLMClient(),
            vector_store=InMemoryVectorStore(),
        )

        index_response = client.post("/api/index/fastapi-docs")
        assert index_response.status_code == 200
        assert index_response.json()["documents"] == 2
        assert index_response.json()["chunks"] >= 2

        chat_response = client.post(
            "/api/chat",
            json=ChatRequest(question="FastAPI 的 Depends 是干什么的？").model_dump(),
        )
        body = chat_response.json()

        assert chat_response.status_code == 200
        assert body["no_answer"] is False
        assert body["citations"]
        assert body["citations"][0]["section"] == "Dependencies"


def test_chat_rejects_out_of_scope_question() -> None:
    app = build_test_app()
    with TestClient(app) as client:
        settings = client.app.state.settings.model_copy(update={"llm_api_key": "test-key", "min_search_score": 0.6})
        client.app.state.settings = settings
        client.app.state.rag_service = RAGService(
            settings=settings,
            docs_loader=FakeDocsLoader(),
            chunker=TitleAwareChunker(settings),
            llm_client=FakeLLMClient(),
            vector_store=InMemoryVectorStore(),
        )

        client.post("/api/index/fastapi-docs")
        chat_response = client.post(
            "/api/chat",
            json={"question": "Flask 有哪些插件生态优势？", "history": []},
        )
        body = chat_response.json()

        assert chat_response.status_code == 200
        assert body["no_answer"] is True
        assert body["answer"] == NO_ANSWER_TEXT


def test_chat_answers_small_talk_without_retrieval() -> None:
    app = build_test_app()
    with TestClient(app) as client:
        chat_response = client.post("/api/chat", json={"question": "hi", "history": []})
        body = chat_response.json()

        assert chat_response.status_code == 200
        assert body["no_answer"] is False
        assert body["citations"] == []
        assert "FastAPI" in body["answer"]
