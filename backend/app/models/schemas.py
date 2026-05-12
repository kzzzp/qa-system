from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1)


class Citation(BaseModel):
    title: str
    url: str
    section: str
    snippet: str
    score: float


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    history: list[ChatMessage] = Field(default_factory=list)


class ChatResponse(BaseModel):
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    no_answer: bool
    latency_ms: int


class IndexResult(BaseModel):
    documents: int
    chunks: int
    updated_at: datetime


class HealthResponse(BaseModel):
    status: str
    collection: str
    has_api_key: bool
    indexed: bool

