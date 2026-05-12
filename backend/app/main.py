from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router as api_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.services.chunking import TitleAwareChunker
from app.services.docs_loader import FastAPIDocsLoader
from app.services.llm_client import OpenAICompatibleClient
from app.services.qdrant_store import QdrantStore
from app.services.rag_service import RAGService


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging()

    docs_loader = FastAPIDocsLoader(settings)
    chunker = TitleAwareChunker(settings)
    llm_client = OpenAICompatibleClient(settings)
    vector_store = QdrantStore(settings)
    rag_service = RAGService(settings, docs_loader, chunker, llm_client, vector_store)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = settings
        app.state.rag_service = rag_service
        yield
        await rag_service.aclose()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router, prefix=settings.api_prefix)
    return app


app = create_app()

