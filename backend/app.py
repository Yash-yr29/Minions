import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException

logger = logging.getLogger("videomind.api")

from backend.rag_service import (
    InvalidInputError,
    RAGService,
    ServiceUnavailableError,
    VideoNotFoundError,
)
from backend.schemas import (
    ChatRequest,
    ChatResponse,
    HealthResponse,
    IngestRequest,
    IngestResponse,
    SummaryRequest,
    SummaryResponse,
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
    title="VideoMind YouTube RAG API",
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


@app.get("/health", response_model=HealthResponse)
def health_check():
    if _rag_service is None or not _rag_service.check_health():
        raise HTTPException(
            status_code=503,
            detail="Vectorstore or RAG service is not ready.",
        )
    return HealthResponse(status="ok", vectorstore="ready")


@app.post("/api/v1/videos/ingest", response_model=IngestResponse)
def ingest_video(request: IngestRequest):
    service = _get_service()
    try:
        result = service.ingest_video(request.video_url)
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
def chat_with_video(request: ChatRequest):
    service = _get_service()
    try:
        result = service.chat(
            video_id=request.video_id,
            question=request.question,
            top_k=request.top_k,
        )
        return ChatResponse(**result)
    except InvalidInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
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


@app.post("/api/v1/summary", response_model=SummaryResponse)
def summarize_video(request: SummaryRequest):
    service = _get_service()
    try:
        result = service.summarize(video_id=request.video_id)
        return SummaryResponse(**result)
    except InvalidInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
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
