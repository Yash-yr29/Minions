"""Offline & optional local-cache evaluation script for Minions RAG components."""
import json
import os
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock

from langchain_core.documents import Document

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.retriever import HybridRetriever, bm25_rank
from backend.router import QueryRouter
from ingestion.chunker import split_documents


def evaluate_router() -> tuple[int, int, float]:
    cases = [
        ("What is in the vedio ?", "VIDEO_ONLY", "Sample Video"),
        ("What is in the videio ?", "VIDEO_ONLY", "Sample Video"),
        ("what is it ??", "VIDEO_ONLY", "Snow Leopard Expedition in Spiti Valley"),
        ("What did the speaker say about tool calling?", "VIDEO_ONLY", None),
        ("What is RAG?", "GENERAL_KNOWLEDGE", None),
        ("Explain transformers", "GENERAL_KNOWLEDGE", None),
        ("Compare what this video shows with best practices in general", "HYBRID", None),
    ]
    router = QueryRouter(llm=None)
    passed = 0
    t0 = time.perf_counter()
    for query, expected, title in cases:
        decision = router.route(query, [], video_title=title)
        if decision.route == expected:
            passed += 1
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return passed, len(cases), elapsed_ms


def evaluate_retriever_synthetic() -> tuple[int, int, int, float]:
    docs = [
        Document(page_content="Introduction to AI agents and workflows.", metadata={"start_time": 0.0, "end_time": 10.0}),
        Document(page_content="How to use bind_tools with ChatOpenAI in LangChain.", metadata={"start_time": 15.0, "end_time": 25.0}),
        Document(page_content="Using ThreadPoolExecutor for concurrent execution.", metadata={"start_time": 30.0, "end_time": 40.0}),
        Document(page_content="Hinglish transcript: hum ChromaDB filter use karte hain.", metadata={"start_time": 45.0, "end_time": 55.0}),
    ]
    cases = [
        ("bind_tools ChatOpenAI", "bind_tools"),
        ("ThreadPoolExecutor", "ThreadPoolExecutor"),
        ("ChromaDB filter", "ChromaDB"),
    ]

    mock_vs = MagicMock()
    # Simulated semantic-only miss on exact code/Hinglish terms
    mock_vs.similarity_search.return_value = [docs[0]]
    mock_vs.get.return_value = {
        "documents": [d.page_content for d in docs],
        "metadatas": [d.metadata for d in docs],
    }

    retriever = HybridRetriever()
    semantic_hits = 0
    hybrid_hits = 0
    t0 = time.perf_counter()
    for query, expected_substr in cases:
        if any(expected_substr in d.page_content for d in mock_vs.similarity_search.return_value[:1]):
            semantic_hits += 1
        results = retriever.retrieve(mock_vs, "dQw4w9WgXcQ", query, top_k=2)
        if any(expected_substr in d.page_content for d in results):
            hybrid_hits += 1
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return semantic_hits, hybrid_hits, len(cases), elapsed_ms


def evaluate_real_cached_transcript() -> None:
    """Measure real chunk timestamp monotonicity & BM25 query latency if cache/ exists."""
    cache_dir = Path("cache/transcripts")
    if not cache_dir.exists():
        print("Real Cached Transcript Check: skipped (no local cache/transcripts/ directory)")
        return

    json_files = sorted(cache_dir.glob("*.json"))
    if not json_files:
        print("Real Cached Transcript Check: skipped (no cached JSON transcripts found)")
        return

    sample_file = json_files[0]
    with sample_file.open("r", encoding="utf-8") as f:
        segments = json.load(f)

    docs = [
        Document(
            page_content=seg["text"],
            metadata={
                "start_time": float(seg["start"]),
                "end_time": float(seg["start"] + seg["duration"]),
            },
        )
        for seg in segments
        if seg.get("text", "").strip()
    ]
    chunks = split_documents(docs)
    starts = [c.metadata["start_time"] for c in chunks]
    monotonic = all(starts[i] <= starts[i + 1] for i in range(len(starts) - 1))
    distinct_starts = len(set(starts))

    t0 = time.perf_counter()
    sample_query = chunks[len(chunks) // 2].page_content.split()[0] if chunks else "test"
    ranked = bm25_rank(sample_query, chunks)
    bm25_ms = (time.perf_counter() - t0) * 1000.0
    print(
        f"Real Cached Transcript ({sample_file.name}): {len(chunks)} chunks, "
        f"monotonic={monotonic}, distinct_start_times={distinct_starts}/{len(chunks)}, "
        f"BM25 latency={bm25_ms:.2f} ms (top_score={ranked[0][1]:.2f})"
    )


if __name__ == "__main__":
    r_pass, r_total, r_ms = evaluate_router()
    s_hit, h_hit, ret_total, ret_ms = evaluate_retriever_synthetic()
    print(f"Router Accuracy (deterministic): {r_pass}/{r_total} ({100 * r_pass / r_total:.0f}%) in {r_ms:.2f} ms")
    print(f"Synthetic Semantic-Only Hit@2 (simulated misses): {s_hit}/{ret_total} ({100 * s_hit / ret_total:.0f}%)")
    print(f"Hybrid (BM25 + RRF + Rerank) Hit@2: {h_hit}/{ret_total} ({100 * h_hit / ret_total:.0f}%) in {ret_ms:.2f} ms")
    evaluate_real_cached_transcript()
