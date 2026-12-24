from collections import defaultdict, deque
from contextlib import asynccontextmanager
import json
import logging
import math
import threading
import time
from typing import Deque, Dict, Tuple

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from openai import APIStatusError

logger = logging.getLogger("minions.api")

from backend.rag_service import (
    BatchLimitExceededError,
    InvalidInputError,
    RAGService,
    ServiceUnavailableError,
    VideoNotFoundError,
)
from backend.schemas import (
    ChatRequest,
    ChatResponse,
    ConversationHistoryResponse,
    HealthResponse,
    IngestRequest,
    IngestResponse,
    SummaryRequest,
    SummaryResponse,
)


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter.

    NOTE: Intended for single-process local development only. Not sufficient
    for multi-worker or distributed production deployments.
    """

    def __init__(self, limits: Dict[str, Tuple[int, int]]) -> None:
        # limits maps endpoint_name -> (max_requests, window_seconds)
        self.limits = limits
        self._buckets: Dict[Tuple[str, str], Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, endpoint: str, client_host: str) -> None:
        cfg = self.limits.get(endpoint)
        if not cfg:
            return
        max_requests, window_seconds = cfg
        now = time.monotonic()
        cutoff = now - window_seconds
        key = (endpoint, client_host or "unknown")

        with self._lock:
            q = self._buckets[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= max_requests:
                retry_after = max(1, math.ceil(q[0] + window_seconds - now))
                raise HTTPException(
                    status_code=429,
                    detail="Rate limit exceeded. Please retry later.",
                    headers={"Retry-After": str(retry_after)},
                )
            q.append(now)


_rate_limiter = SlidingWindowRateLimiter(
    limits={
        "chat": (30, 60),
        "summary": (10, 60),
        "ingest": (10, 60),
    }
)

_rag_service: RAGService | None = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _rag_service
    try:
        _rag_service = RAGService()
    except ServiceUnavailableError:
        _rag_service = None
    yield
    _rag_service = None


app = FastAPI(
    title="Minions YouTube RAG API",
    version="1.0.0",
    description="Local FastAPI backend for the Minions Chrome Extension.",
    lifespan=lifespan,
)


def _get_service() -> RAGService:
    if _rag_service is None:
        raise HTTPException(
            status_code=503,
            detail="RAG service is unavailable. Check .env and local dependencies.",
        )
    return _rag_service


def _client_host(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@app.get("/health", response_model=HealthResponse)
def health_check():
    if _rag_service is None or not _rag_service.check_health():
        raise HTTPException(
            status_code=503,
            detail="Vectorstore or RAG service is not ready.",
        )
    return HealthResponse(status="ok", vectorstore="ready")


@app.post("/api/v1/videos/ingest", response_model=IngestResponse)
def ingest_video(request_body: IngestRequest, request: Request):
    _rate_limiter.check("ingest", _client_host(request))
    service = _get_service()
    try:
        result = service.ingest_video(request_body.video_url)
        return IngestResponse(**result)
    except InvalidInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ServiceUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception:
        logger.exception("Ingest failed")
        raise HTTPException(
            status_code=500,
            detail="Failed to ingest video. Ensure Ollama is running and the transcript is accessible.",
        )


@app.post("/api/v1/chat", response_model=ChatResponse)
def chat_with_video(request_body: ChatRequest, request: Request):
    _rate_limiter.check("chat", _client_host(request))
    service = _get_service()
    try:
        result = service.chat(
            video_id=request_body.video_id,
            question=request_body.question,
            top_k=request_body.top_k,
            session_id=request_body.session_id,
            video_title=request_body.video_title,
        )
        return ChatResponse(**result)
    except InvalidInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except APIStatusError as exc:
        if getattr(exc, "status_code", None) == 402:
            raise HTTPException(
                status_code=402,
                detail="OpenRouter credit or in-flight limit reached. Please retry in a moment or check your OpenRouter balance.",
            )
        logger.exception("Chat OpenRouter API error")
        raise HTTPException(status_code=503, detail="Upstream LLM service error.")
    except VideoNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ServiceUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception:
        logger.exception("Chat failed")
        raise HTTPException(
            status_code=500,
            detail="Failed to generate chat response.",
        )


@app.post("/api/v1/chat/stream")
def chat_with_video_stream(request_body: ChatRequest, request: Request):
    _rate_limiter.check("chat", _client_host(request))
    service = _get_service()

    def event_stream():
        try:
            for event in service.chat_stream(
                video_id=request_body.video_id,
                question=request_body.question,
                top_k=request_body.top_k,
                session_id=request_body.session_id,
                video_title=request_body.video_title,
            ):
                yield f"data: {json.dumps(event)}\n\n"
        except InvalidInputError as exc:
            yield f"data: {json.dumps({'type': 'error', 'status': 400, 'detail': str(exc)})}\n\n"
        except APIStatusError as exc:
            if getattr(exc, "status_code", None) == 402:
                yield f"data: {json.dumps({'type': 'error', 'status': 402, 'detail': 'OpenRouter credit or in-flight limit reached. Please retry in a moment or check your OpenRouter balance.'})}\n\n"
            else:
                logger.exception("Chat stream OpenRouter API error")
                yield f"data: {json.dumps({'type': 'error', 'status': 503, 'detail': 'Upstream LLM service error.'})}\n\n"
        except VideoNotFoundError as exc:
            yield f"data: {json.dumps({'type': 'error', 'status': 404, 'detail': str(exc)})}\n\n"
        except ServiceUnavailableError as exc:
            yield f"data: {json.dumps({'type': 'error', 'status': 503, 'detail': str(exc)})}\n\n"
        except Exception:
            logger.exception("Chat stream failed")
            yield f"data: {json.dumps({'type': 'error', 'status': 500, 'detail': 'Failed to generate chat response.'})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.get("/api/v1/conversations/{session_id}", response_model=ConversationHistoryResponse)
def get_conversation_history(session_id: str, video_id: str):
    service = _get_service()
    try:
        result = service.get_conversation_history(session_id=session_id, video_id=video_id)
        return ConversationHistoryResponse(**result)
    except InvalidInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        logger.exception("Failed to load conversation history")
        raise HTTPException(
            status_code=500,
            detail="Failed to load conversation history.",
        )


@app.post("/api/v1/summary", response_model=SummaryResponse)
def summarize_video(request_body: SummaryRequest, request: Request):
    _rate_limiter.check("summary", _client_host(request))
    service = _get_service()
    try:
        result = service.summarize(video_id=request_body.video_id)
        return SummaryResponse(**result)
    except InvalidInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except BatchLimitExceededError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except APIStatusError as exc:
        if getattr(exc, "status_code", None) == 402:
            raise HTTPException(
                status_code=402,
                detail="OpenRouter credit or in-flight limit reached. Please retry in a moment or check your OpenRouter balance.",
            )
        logger.exception("Summary OpenRouter API error")
        raise HTTPException(status_code=503, detail="Upstream LLM service error.")
    except VideoNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ServiceUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception:
        logger.exception("Summary failed")
        raise HTTPException(
            status_code=500,
            detail="Failed to generate video summary.",
        )
