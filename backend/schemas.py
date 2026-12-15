from typing import List
from pydantic import BaseModel, Field

# Pydantic schemas for request validation and response serialization.

class HealthResponse(BaseModel):
    status: str
    vectorstore: str


class IngestRequest(BaseModel):
    video_url: str = Field(..., min_length=1, description="YouTube video URL")


class IngestResponse(BaseModel):
    video_id: str
    added: int
    skipped: int
    total: int


class ChatRequest(BaseModel):
    video_id: str = Field(..., min_length=1, description="YouTube video ID")
    question: str = Field(..., min_length=1, description="User question about the video")
    top_k: int = Field(default=4, ge=1, le=20, description="Number of chunks to retrieve")


class SourceChunk(BaseModel):
    text: str
    start_time: float
    end_time: float


class ChatResponse(BaseModel):
    video_id: str
    answer: str
    sources: List[SourceChunk]


class SummaryRequest(BaseModel):
    video_id: str = Field(..., min_length=1, description="YouTube video ID")


class KeyMoment(BaseModel):
    start_time: float
    end_time: float
    text: str


class SummaryResponse(BaseModel):
    video_id: str
    summary: str
    key_moments: List[KeyMoment]
