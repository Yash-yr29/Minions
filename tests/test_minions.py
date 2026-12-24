import json
import os
import tempfile
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from langchain_core.documents import Document
from langchain_core.messages import HumanMessage, SystemMessage

import backend.app as app_mod
from backend.memory import ConversationStore
from backend.rag_service import RAGService
from backend.retriever import HybridRetriever, bm25_rank
from backend.router import QueryRouter
from backend.schemas import IngestRequest
from ingestion.YT import extract_video_id
from ingestion.chunker import split_documents


def _build_test_service(tmp_dir: str, max_batch_chars: int = 100, max_map_batches: int = 2):
    mock_vs = MagicMock()
    mock_vs.get.return_value = {"ids": ["id1"], "documents": [], "metadatas": []}
    mock_vs.similarity_search.return_value = [
        Document(
            page_content="Tool calling lets an LLM invoke functions.",
            metadata={"video_id": "dQw4w9WgXcQ", "start_time": 10.0, "end_time": 20.0},
        )
    ]
    mock_llm = MagicMock()
    mock_llm.invoke.return_value = "- Tool calling connects functions to LLMs."
    mock_llm.stream.return_value = [
        SimpleNamespace(content="- Tool calling "),
        SimpleNamespace(content="connects functions."),
    ]

    svc = RAGService.__new__(RAGService)
    svc.max_batch_chars = max_batch_chars
    svc.max_map_batches = max_map_batches
    svc.max_history_exchanges = 6
    svc.vectorstore = mock_vs
    svc.llm = mock_llm
    svc.memory = ConversationStore(db_path=os.path.join(tmp_dir, "test.db"))
    svc.router = QueryRouter(mock_llm)
    svc.retriever = HybridRetriever()
    svc._locks_guard = threading.Lock()
    svc._ingest_locks = {}
    svc._ingest_refcounts = {}
    return svc, mock_vs, mock_llm


def test_bm25_and_hybrid_retriever_prefers_keyword_and_semantic_overlap():
    docs = [
        Document(page_content="General overview of machine learning", metadata={"start_time": 0.0, "end_time": 5.0}),
        Document(page_content="Use ThreadPoolExecutor and ChromaDB filter", metadata={"start_time": 12.0, "end_time": 18.0}),
    ]
    ranked = bm25_rank("ChromaDB filter", docs)
    assert ranked[0][0] == 1 and ranked[0][1] > 0

    mock_vs = MagicMock()
    mock_vs.similarity_search.return_value = [docs[0]]
    mock_vs.get.return_value = {
        "documents": [d.page_content for d in docs],
        "metadatas": [d.metadata for d in docs],
    }
    retriever = HybridRetriever()
    results = retriever.retrieve(mock_vs, "dQw4w9WgXcQ", "ChromaDB filter", top_k=2)
    assert len(results) == 2
    assert any("ChromaDB" in r.page_content for r in results)


def test_input_validation_and_schemas():
    with tempfile.TemporaryDirectory() as tmp:
        svc, _, _ = _build_test_service(tmp)
        app_mod._rag_service = svc
        app_mod._rate_limiter = app_mod.SlidingWindowRateLimiter({"chat": (30, 60), "summary": (10, 60), "ingest": (10, 60)})
        client = TestClient(app_mod.app)

        assert client.post("/api/v1/chat", json={"video_id": "dQw4w9WgXcQ", "question": "a" * 2001}).status_code == 422
        assert client.post("/api/v1/chat", json={"video_id": "bad_id", "question": "hi"}).status_code == 422
        assert client.post("/api/v1/videos/ingest", json={"video_url": "https://evil.com/watch?v=dQw4w9WgXcQ"}).status_code == 422
        assert IngestRequest(video_url="https://youtu.be/dQw4w9WgXcQ").video_url.startswith("https://")


def test_router_memory_isolation_and_streaming():
    with tempfile.TemporaryDirectory() as tmp:
        svc, mock_vs, mock_llm = _build_test_service(tmp)
        app_mod._rag_service = svc
        app_mod._rate_limiter = app_mod.SlidingWindowRateLimiter({"chat": (30, 60), "summary": (10, 60), "ingest": (10, 60)})
        client = TestClient(app_mod.app)

        # GENERAL_KNOWLEDGE skips vectorstore
        r_gen = client.post("/api/v1/chat", json={"video_id": "dQw4w9WgXcQ", "question": "What is RAG?"})
        assert r_gen.status_code == 200 and r_gen.json()["route"] == "GENERAL_KNOWLEDGE"
        assert mock_vs.similarity_search.call_count == 0
        sid = r_gen.json()["session_id"]

        # Cross-video isolation
        assert client.post("/api/v1/chat", json={"session_id": sid, "video_id": "abc12345678", "question": "What is RAG?"}).status_code == 400
        assert client.get(f"/api/v1/conversations/{sid}?video_id=abc12345678").status_code == 400

        # Streaming SSE endpoint
        r_stream = client.post("/api/v1/chat/stream", json={"session_id": sid, "video_id": "dQw4w9WgXcQ", "question": "What did the speaker say in this video?"})
        assert r_stream.status_code == 200
        events = [
            json.loads(line[6:])
            for line in r_stream.text.splitlines()
            if line.startswith("data: ")
        ]
        assert any(e["type"] == "token" for e in events)
        done_evt = [e for e in events if e["type"] == "done"][-1]
        assert done_evt["route"] == "VIDEO_ONLY"
        assert "Tool calling" in done_evt["answer"]

        # Role separation check
        msgs_sent = mock_llm.stream.call_args[0][0]
        assert isinstance(msgs_sent[0], SystemMessage)
        assert isinstance(msgs_sent[1], HumanMessage) and "<untrusted_transcript>" in msgs_sent[1].content


def test_concurrent_ingest_lock_batch_limit_and_rate_limit():
    with tempfile.TemporaryDirectory() as tmp:
        svc, mock_vs, mock_llm = _build_test_service(tmp)
        app_mod._rag_service = svc
        app_mod._rate_limiter = app_mod.SlidingWindowRateLimiter({"chat": (30, 60), "summary": (1, 60), "ingest": (10, 60)})
        client = TestClient(app_mod.app)

        ingest_calls = {"count": 0}
        indexed = set()

        def fake_get(where=None, **kw):
            vid = (where or {}).get("video_id")
            return {"ids": ["x"]} if vid in indexed else {"ids": []}

        def fake_load(url):
            ingest_calls["count"] += 1
            time.sleep(0.05)
            indexed.add("vid11111111")
            return [Document(page_content="hi", metadata={"start_time": 0.0, "end_time": 1.0})]

        mock_vs.get.side_effect = fake_get
        with patch("backend.rag_service.load_youtube_documents", side_effect=fake_load), \
             patch("backend.rag_service.split_documents", return_value=[Document(page_content="hi", metadata={"start_time": 0.0, "end_time": 1.0})]), \
             patch("backend.rag_service.store_video_chunks", return_value={"added": 1, "skipped": 0, "total": 1}):
            t1 = threading.Thread(target=svc.ingest_video, args=("https://youtu.be/vid11111111",))
            t2 = threading.Thread(target=svc.ingest_video, args=("https://youtu.be/vid11111111",))
            t1.start()
            t2.start()
            t1.join()
            t2.join()
            assert ingest_calls["count"] == 1
            assert len(svc._ingest_locks) == 0

        # Batch limit + Rate limit
        mock_vs.get.side_effect = None
        mock_vs.get.return_value = {
            "ids": ["1", "2", "3"],
            "documents": ["a" * 80, "b" * 80, "c" * 80],
            "metadatas": [
                {"start_time": 1.0, "end_time": 2.0},
                {"start_time": 3.0, "end_time": 4.0},
                {"start_time": 5.0, "end_time": 6.0},
            ],
        }
        mock_llm.invoke.reset_mock()
        assert client.post("/api/v1/summary", json={"video_id": "dQw4w9WgXcQ"}).status_code == 400
        assert mock_llm.invoke.call_count == 0
        r_429 = client.post("/api/v1/summary", json={"video_id": "dQw4w9WgXcQ"})
        assert r_429.status_code == 429 and "Retry-After" in r_429.headers
        assert client.get("/health").status_code == 200


def test_chunker_word_boundary_overlap_preserves_timestamps():
    docs = [
        Document(page_content="First segment talks about neural networks.", metadata={"start_time": 0.0, "end_time": 5.0}),
        Document(page_content="Second segment explains gradient descent clearly.", metadata={"start_time": 5.0, "end_time": 12.0}),
    ]
    chunks = split_documents(docs, chunk_size=50, chunk_overlap=18)
    assert len(chunks) == 2
    # Overlap should start on a whole word, not cut mid-word
    assert chunks[1].page_content.startswith("neural networks.") or chunks[1].page_content.startswith("networks.")
    assert chunks[0].metadata["start_time"] == 0.0
    assert chunks[1].metadata["end_time"] == 12.0


def test_extract_video_id_supports_shorts_watch_and_short_url():
    assert extract_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_video_id("https://youtu.be/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_video_id("https://www.youtube.com/shorts/dQw4w9WgXcQ") == "dQw4w9WgXcQ"


def test_chunker_advances_start_time_across_chunks():
    docs = [
        Document(page_content="Segment zero content here " * 3, metadata={"start_time": 0.0, "end_time": 10.0}),
        Document(page_content="Segment one content here " * 3, metadata={"start_time": 10.0, "end_time": 20.0}),
        Document(page_content="Segment two content here " * 3, metadata={"start_time": 20.0, "end_time": 30.0}),
        Document(page_content="Segment three content here " * 3, metadata={"start_time": 30.0, "end_time": 40.0}),
    ]
    chunks = split_documents(docs, chunk_size=100, chunk_overlap=20)
    assert len(chunks) >= 3
    starts = [c.metadata["start_time"] for c in chunks]
    assert starts[0] == 0.0
    assert starts[-1] > 0.0
    assert all(starts[i] <= starts[i + 1] for i in range(len(starts) - 1))


def test_summary_cache_and_retriever_corpus_cache():
    with tempfile.TemporaryDirectory() as tmp:
        svc, mock_vs, mock_llm = _build_test_service(tmp, max_batch_chars=500, max_map_batches=5)
        mock_vs.get.return_value = {
            "ids": ["1", "2"],
            "documents": ["Intro to LangChain agents.", "Using bind_tools in LangChain."],
            "metadatas": [
                {"start_time": 0.0, "end_time": 10.0},
                {"start_time": 10.0, "end_time": 20.0},
            ],
        }
        mock_llm.invoke.return_value = "- LangChain tool calling summary."

        first = svc.summarize("dQw4w9WgXcQ")
        second = svc.summarize("dQw4w9WgXcQ")
        assert first == second
        assert mock_llm.invoke.call_count == 1  # second call served from SQLite cache!

        mock_vs.get.reset_mock()
        retriever = HybridRetriever()
        retriever.retrieve(mock_vs, "dQw4w9WgXcQ", "bind_tools", top_k=2)
        retriever.retrieve(mock_vs, "dQw4w9WgXcQ", "LangChain", top_k=2)
        assert mock_vs.get.call_count == 1  # BM25 corpus served from memory cache!
        retriever.invalidate("dQw4w9WgXcQ")
        retriever.retrieve(mock_vs, "dQw4w9WgXcQ", "LangChain", top_k=2)
        assert mock_vs.get.call_count == 2


def test_video_title_resolves_whole_video_opener_and_chat_402():
    with tempfile.TemporaryDirectory() as tmp:
        svc, mock_vs, mock_llm = _build_test_service(tmp)
        app_mod._rag_service = svc
        app_mod._rate_limiter = app_mod.SlidingWindowRateLimiter({"chat": (30, 60), "summary": (10, 60), "ingest": (10, 60)})
        client = TestClient(app_mod.app)

        decision = svc.router.route("what is it ??", [], video_title="Snow Leopard Expedition")
        assert decision.route == "VIDEO_ONLY"
        assert "Snow Leopard Expedition" in decision.rewritten_question

        import httpx
        from openai import APIStatusError
        req = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
        resp = httpx.Response(402, request=req)
        mock_llm.invoke.side_effect = APIStatusError("No credits", response=resp, body=None)
        r = client.post(
            "/api/v1/chat",
            json={
                "video_id": "dQw4w9WgXcQ",
                "question": "What did the speaker say in this video?",
                "video_title": "Demo Video",
            },
        )
        assert r.status_code == 402
        assert "credit" in r.json()["detail"].lower()
