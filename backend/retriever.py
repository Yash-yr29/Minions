import math
import re
from collections import Counter
from typing import Any, Dict, List, Tuple

from langchain_core.documents import Document

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u0900-\u097F]+")


def _tokenize(text: str) -> List[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text or "")]


def bm25_rank(
    query: str,
    docs: List[Document],
    k1: float = 1.5,
    b: float = 0.75,
) -> List[Tuple[int, float]]:
    """Pure-Python BM25 scoring over a list of Documents.

    Returns list of (doc_index, score) sorted descending by score.
    """
    if not docs:
        return []

    query_terms = _tokenize(query)
    if not query_terms:
        return [(i, 0.0) for i in range(len(docs))]

    tokenized_docs = [_tokenize(d.page_content) for d in docs]
    n_docs = len(tokenized_docs)
    avgdl = sum(len(t) for t in tokenized_docs) / max(1, n_docs)

    doc_freqs: Counter[str] = Counter()
    for tokens in tokenized_docs:
        doc_freqs.update(set(tokens))

    scores: List[Tuple[int, float]] = []
    for idx, tokens in enumerate(tokenized_docs):
        dl = len(tokens)
        if dl == 0:
            scores.append((idx, 0.0))
            continue

        tf_map = Counter(tokens)
        score = 0.0
        for term in query_terms:
            tf = tf_map.get(term, 0)
            if tf == 0:
                continue
            df = doc_freqs.get(term, 0)
            idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
            denom = tf + k1 * (1.0 - b + b * (dl / max(1.0, avgdl)))
            score += idf * ((tf * (k1 + 1.0)) / denom)
        scores.append((idx, score))

    scores.sort(key=lambda item: item[1], reverse=True)
    return scores


class HybridRetriever:
    """Combines ChromaDB semantic search with BM25 keyword search via Reciprocal Rank Fusion."""

    def __init__(self, rrf_k: int = 60) -> None:
        self.rrf_k = rrf_k

    @staticmethod
    def _doc_key(doc: Document) -> Tuple[str, str]:
        meta = doc.metadata or {}
        return (str(meta.get("start_time", "")), doc.page_content.strip())

    def retrieve(
        self,
        vectorstore: Any,
        video_id: str,
        query: str,
        top_k: int = 4,
    ) -> List[Document]:
        semantic_k = max(top_k * 2, 8)
        semantic_docs: List[Document] = vectorstore.similarity_search(
            query,
            k=semantic_k,
            filter={"video_id": video_id},
        )

        # Fetch video-scoped chunks for BM25 keyword scoring
        raw = vectorstore.get(
            where={"video_id": video_id},
            include=["documents", "metadatas"],
        )
        raw_docs = raw.get("documents") or []
        raw_metas = raw.get("metadatas") or []

        all_video_docs: List[Document] = [
            Document(page_content=text, metadata=meta or {})
            for text, meta in zip(raw_docs, raw_metas)
            if isinstance(text, str) and text.strip()
        ]

        if not all_video_docs:
            return semantic_docs[:top_k]

        bm25_scores = bm25_rank(query, all_video_docs)
        bm25_docs = [all_video_docs[idx] for idx, score in bm25_scores[:semantic_k] if score > 0.0]

        fused_scores: Dict[Tuple[str, str], float] = {}
        doc_by_key: Dict[Tuple[str, str], Document] = {}

        for rank, doc in enumerate(semantic_docs, start=1):
            key = self._doc_key(doc)
            doc_by_key[key] = doc
            fused_scores[key] = fused_scores.get(key, 0.0) + 1.0 / (self.rrf_k + rank)

        for rank, doc in enumerate(bm25_docs, start=1):
            key = self._doc_key(doc)
            doc_by_key.setdefault(key, doc)
            fused_scores[key] = fused_scores.get(key, 0.0) + 1.0 / (self.rrf_k + rank)

        ranked_keys = sorted(fused_scores.keys(), key=lambda k: fused_scores[k], reverse=True)
        return [doc_by_key[k] for k in ranked_keys[:top_k]]
