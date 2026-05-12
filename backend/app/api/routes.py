from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.models.schemas import ChatRequest, ChatResponse, HealthResponse, IndexResult

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    rag_service = request.app.state.rag_service
    return await rag_service.health()


@router.post("/index/fastapi-docs", response_model=IndexResult)
async def rebuild_fastapi_index(request: Request) -> IndexResult:
    rag_service = request.app.state.rag_service
    try:
        return await rag_service.build_index()
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/chat", response_model=ChatResponse)
async def chat(request: Request, payload: ChatRequest) -> ChatResponse:
    rag_service = request.app.state.rag_service
    try:
        return await rag_service.answer_question(payload)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/chat/stream")
async def chat_stream(request: Request, payload: ChatRequest):
    rag_service = request.app.state.rag_service
    return StreamingResponse(
        rag_service.answer_question_stream(payload),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )

