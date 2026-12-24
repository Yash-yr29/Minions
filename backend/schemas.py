import math
import re
import uuid
from typing import List, Optional
from urllib.parse import parse_qs, urlparse

from pydantic import BaseModel, Field, field_validator, model_validator

# Pydantic schemas for request validation and response serialization.

VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
ALLOWED_YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "www.youtu.be",
}


class HealthResponse(BaseModel):
    status: str
    vectorstore: str


class IngestRequest(BaseModel):
    video_url: str = Field(
        ...,
        min_length=1,
        max_length=2048,
        description="YouTube video URL",
    )

    @field_validator("video_url")
    @classmethod
    def validate_youtube_url(cls, v: str) -> str:
        url = v.strip()
        if not url:
            raise ValueError("video_url must not be empty.")
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            raise ValueError("video_url must use http or https scheme.")
        host = (parsed.hostname or "").lower()
        if host not in ALLOWED_YOUTUBE_HOSTS:
            raise ValueError("Unsupported URL host; only YouTube URLs are allowed.")

        if host in {"youtu.be", "www.youtu.be"}:
            vid = parsed.path.lstrip("/").split("/")[0]
        elif parsed.path == "/watch":
            vid = parse_qs(parsed.query).get("v", [""])[0]
        elif parsed.path.startswith("/shorts/"):
            vid = parsed.path.split("/")[2] if len(parsed.path.split("/")) > 2 else ""
        else:
            vid = ""

        if not VIDEO_ID_RE.match(vid):
            raise ValueError("Could not find a valid 11-character YouTube video ID in URL.")
        return url


class IngestResponse(BaseModel):
    video_id: str
    added: int
    skipped: int
    total: int


class ChatRequest(BaseModel):
    session_id: Optional[str] = Field(
        default=None,
        max_length=64,
        description="Conversation session UUID",
    )
    video_id: str = Field(
        ...,
        min_length=11,
        max_length=11,
        description="11-character YouTube video ID",
    )
    question: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="User question about the video",
    )
    video_title: Optional[str] = Field(
        default=None,
        max_length=300,
        description="Active YouTube video title for query context",
    )
    top_k: int = Field(default=4, ge=1, le=20, description="Number of chunks to retrieve")

    @field_validator("video_title")
    @classmethod
    def validate_video_title(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        clean = v.strip()
        return clean or None

    @field_validator("session_id")
    @classmethod
    def validate_session_id(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        clean = v.strip()
        if not clean:
            return None
        try:
            uuid.UUID(clean)
        except ValueError as exc:
            raise ValueError("session_id must be a valid UUID.") from exc
        return clean

    @field_validator("video_id")
    @classmethod
    def validate_video_id(cls, v: str) -> str:
        clean = v.strip()
        if not VIDEO_ID_RE.match(clean):
            raise ValueError("video_id must be a valid 11-character YouTube ID.")
        return clean

    @field_validator("question")
    @classmethod
    def validate_question(cls, v: str) -> str:
        clean = v.strip()
        if not clean:
            raise ValueError("question must not be empty.")
        if len(clean) > 2000:
            raise ValueError("question must not exceed 2000 characters.")
        return clean


class SourceChunk(BaseModel):
    text: str
    start_time: float
    end_time: float

    @model_validator(mode="after")
    def validate_timestamps(self) -> "SourceChunk":
        if not (math.isfinite(self.start_time) and math.isfinite(self.end_time)):
            raise ValueError("Timestamps must be finite numbers.")
        if self.start_time < 0 or self.end_time < 0:
            raise ValueError("Timestamps must be non-negative.")
        if self.start_time > self.end_time:
            raise ValueError("start_time must not exceed end_time.")
        return self


class ChatResponse(BaseModel):
    session_id: str
    video_id: str
    route: str
    question: str
    rewritten_question: str
    answer: str
    sources: List[SourceChunk]


class ConversationMessage(BaseModel):
    message_id: int
    role: str
    content: str
    route: Optional[str] = None
    sources: List[SourceChunk] = Field(default_factory=list)
    created_at: str


class ConversationHistoryResponse(BaseModel):
    session_id: str
    video_id: str
    messages: List[ConversationMessage]


class SummaryRequest(BaseModel):
    video_id: str = Field(
        ...,
        min_length=11,
        max_length=11,
        description="11-character YouTube video ID",
    )

    @field_validator("video_id")
    @classmethod
    def validate_video_id(cls, v: str) -> str:
        clean = v.strip()
        if not VIDEO_ID_RE.match(clean):
            raise ValueError("video_id must be a valid 11-character YouTube ID.")
        return clean


class KeyMoment(BaseModel):
    start_time: float
    end_time: float
    text: str

    @model_validator(mode="after")
    def validate_timestamps(self) -> "KeyMoment":
        if not (math.isfinite(self.start_time) and math.isfinite(self.end_time)):
            raise ValueError("Timestamps must be finite numbers.")
        if self.start_time < 0 or self.end_time < 0:
            raise ValueError("Timestamps must be non-negative.")
        if self.start_time > self.end_time:
            raise ValueError("start_time must not exceed end_time.")
        return self


class SummaryResponse(BaseModel):
    video_id: str
    summary: str
    key_moments: List[KeyMoment]
