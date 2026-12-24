import math
import re
import threading
from collections import Counter
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from langchain_core.documents import Document

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u0900-\u097F]+")


def _tokenize(text: str) -> List[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text or "")]


@dataclass
class _BM25Corpus:
    docs: List[Document]
    tokenized_docs: List[List[str]]
    tf_maps: List[Counter]
    doc_freqs: Counter
    avgdl: float


def _build_corpus(docs: List[Document]) -> _BM25Corpus:
    tokenized_docs = [_tokenize(d.page_content) for d in docs]
    tf_maps = [Counter(tokens) for tokens in tokenized_docs]
    doc_freqs: Counter = Counter()
    for tokens in tokenized_docs:
        doc_freqs.update(set(tokens))
    avgdl = sum(len(t) for t in tokenized_docs) / max(1, len(tokenized_docs))
    return _BM25Corpus(
        docs=docs,
        tokenized_docs=tokenized_docs,
        tf_maps=tf_maps,
        doc_freqs=doc_freqs,
        avgdl=avgdl,
    )


def _score_corpus(
    query: str,
    corpus: _BM25Corpus,
    k1: float = 1.5,
    b: float = 0.75,
) -> List[Tuple[int, float]]:
    if not corpus.docs:
        return []

    query_terms = _tokenize(query)
    if not query_terms:
        return [(i, 0.0) for i in range(len(corpus.docs))]

    n_docs = len(corpus.docs)
    scores: List[Tuple[int, float]] = []
    for idx, tokens in enumerate(corpus.tokenized_docs):
        dl = len(tokens)
        if dl == 0:
            scores.append((idx, 0.0))
            continue

        tf_map = corpus.tf_maps[idx]
        score = 0.0
        for term in query_terms:
            tf = tf_map.get(term, 0)
            if tf == 0:
                continue
            df = corpus.doc_freqs.get(term, 0)
            idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
            denom = tf + k1 * (1.0 - b + b * (dl / max(1.0, corpus.avgdl)))
            score += idf * ((tf * (k1 + 1.0)) / denom)
        scores.append((idx, score))

    scores.sort(key=lambda item: item[1], reverse=True)
    return scores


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
    return _score_corpus(query, _build_corpus(docs), k1=k1, b=b)


class HybridRetriever:
    """Combines ChromaDB semantic search with cached BM25 keyword search via RRF."""

    def __init__(self, rrf_k: int = 60, max_cached_videos: int = 16) -> None:
        self.rrf_k = rrf_k
        self.max_cached_videos = max_cached_videos
        self._cache_lock = threading.Lock()
        self._corpus_cache: Dict[str, _BM25Corpus] = {}

    def invalidate(self, video_id: Optional[str] = None) -> None:
        with self._cache_lock:
            if video_id is None:
                self._corpus_cache.clear()
            else:
                self._corpus_cache.pop(video_id, None)

    def _get_or_build_corpus(self, vectorstore: Any, video_id: str) -> Optional[_BM25Corpus]:
        with self._cache_lock:
            cached = self._corpus_cache.get(video_id)
            if cached is not None:
                return cached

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
            return None

        corpus = _build_corpus(all_video_docs)
        with self._cache_lock:
            if len(self._corpus_cache) >= self.max_cached_videos:
                oldest_key = next(iter(self._corpus_cache))
                self._corpus_cache.pop(oldest_key, None)
            self._corpus_cache[video_id] = corpus
        return corpus

    @staticmethod
    def _doc_key(doc: Document) -> Tuple[str, str]:
        meta = doc.metadata or {}
        return (str(meta.get("start_time", "")), doc.page_content.strip())

    @staticmethod
    def _rerank_score(query: str, doc_text: str, rrf_score: float) -> float:
        """Boost RRF score with exact phrase match and query-term coverage."""
        q_tokens = _tokenize(query)
        if not q_tokens:
            return rrf_score

        q_unique = set(q_tokens)
        d_list = _tokenize(doc_text)
        d_tokens = set(d_list)
        coverage = sum(1 for t in q_unique if t in d_tokens) / len(q_unique)

        clean_q = " ".join(q_tokens)
        clean_d = " ".join(d_list)
        phrase_bonus = 0.02 if len(q_tokens) >= 2 and clean_q in clean_d else 0.0

        return rrf_score + (0.015 * coverage) + phrase_bonus

    def retrieve(
        self,
        vectorstore: Any,
        video_id: str,
        query: str,
        top_k: int = 4,
    ) -> List[Document]:
        candidate_k = max(top_k * 3, 12)
        semantic_docs: List[Document] = vectorstore.similarity_search(
            query,
            k=candidate_k,
            filter={"video_id": video_id},
        )

        corpus = self._get_or_build_corpus(vectorstore, video_id)
        if corpus is None:
            return semantic_docs[:top_k]

        bm25_scores = _score_corpus(query, corpus)
        bm25_docs = [corpus.docs[idx] for idx, score in bm25_scores[:candidate_k] if score > 0.0]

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

        reranked_scores = {
            k: self._rerank_score(query, doc_by_key[k].page_content, score)
            for k, score in fused_scores.items()
        }
        ranked_keys = sorted(reranked_scores.keys(), key=lambda k: reranked_scores[k], reverse=True)
        return [doc_by_key[k] for k in ranked_keys[:top_k]]
