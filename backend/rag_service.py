# Core service class that wraps ingestion and chat logic for the FastAPI endpoints.
import os
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from langchain_core.documents import Document
from langchain_openai import ChatOpenAI

from embeddings.embed_model import get_embedding_model
from ingestion.YT import extract_video_id, load_youtube_documents
from ingestion.chunker import split_documents
from vectorstore.chroma_store import create_vectorstore, store_video_chunks


class VideoNotFoundError(Exception):
    """Raised when a requested video_id is not indexed in ChromaDB."""


class InvalidInputError(Exception):
    """Raised when input URL or parameters are invalid."""


class ServiceUnavailableError(Exception):
    """Raised when a required local or external service is unavailable."""


class RAGService:
    """Orchestrates existing YouTube RAG components for FastAPI."""

    def __init__(self, max_batch_chars: int = 6000) -> None:
        load_dotenv()
        api_key = os.getenv("OPENROUTER_API_KEY")
        if not api_key:
            raise ServiceUnavailableError("OPENROUTER_API_KEY is not configured in .env")

        self.max_batch_chars = max_batch_chars
        self.embedding_model = get_embedding_model()
        self.vectorstore = create_vectorstore(self.embedding_model)
        self.llm = ChatOpenAI(
            model="openrouter/auto",
            base_url="https://openrouter.ai/api/v1",
            api_key=api_key,
            max_tokens=1200,
        )

    def check_health(self) -> bool:
        try:
            self.vectorstore.get(limit=1, include=[])
            return True
        except Exception:
            return False

    def video_exists(self, video_id: str) -> bool:
        result = self.vectorstore.get(
            where={"video_id": video_id},
            limit=1,
            include=[],
        )
        return bool(result and result.get("ids"))

    def ingest_video(self, video_url: str) -> Dict[str, Any]:
        try:
            video_id = extract_video_id(video_url.strip())
        except ValueError as exc:
            raise InvalidInputError(str(exc)) from exc

        if not video_id:
            raise InvalidInputError("Could not extract a valid YouTube video ID.")

        try:
            docs = load_youtube_documents(video_url.strip())
        except ValueError as exc:
            raise InvalidInputError(str(exc)) from exc

        chunks = split_documents(docs)
        stats = store_video_chunks(
            vectorstore=self.vectorstore,
            chunks=chunks,
            video_id=video_id,
            batch_size=50,
        )
        return {
            "video_id": video_id,
            "added": stats["added"],
            "skipped": stats["skipped"],
            "total": stats["total"],
        }

    def chat(self, video_id: str, question: str, top_k: int = 4) -> Dict[str, Any]:
        clean_id = video_id.strip()
        clean_q = question.strip()
        if not clean_id:
            raise InvalidInputError("video_id must not be empty.")
        if not clean_q:
            raise InvalidInputError("question must not be empty.")

        if not self.video_exists(clean_id):
            raise VideoNotFoundError(f"Video '{clean_id}' is not indexed yet.")

        docs: List[Document] = self.vectorstore.similarity_search(
            clean_q,
            k=top_k,
            filter={"video_id": clean_id},
        )

        if not docs:
            return {
                "video_id": clean_id,
                "answer": "The transcript does not provide enough information to answer this question.",
                "sources": [],
            }

        context_blocks = []
        sources = []
        for doc in docs:
            meta = doc.metadata or {}
            start_t = float(meta.get("start_time", 0.0))
            end_t = float(meta.get("end_time", start_t))
            context_blocks.append(f"[{start_t:.1f}s - {end_t:.1f}s] {doc.page_content}")
            sources.append(
                {
                    "text": doc.page_content,
                    "start_time": start_t,
                    "end_time": end_t,
                }
            )

        prompt = (
            "You are a helpful YouTube video assistant. Answer the question using ONLY the "
            "transcript excerpts below. If the transcript does not contain enough information, "
            "say so clearly. Do not invent facts or timestamps.\n\n"
            f"Transcript excerpts:\n{chr(10).join(context_blocks)}\n\n"
            f"Question: {clean_q}\nAnswer:"
        )
        response = self.llm.invoke(prompt)
        answer = (response.content if hasattr(response, "content") else str(response)).strip()

        return {
            "video_id": clean_id,
            "answer": answer,
            "sources": sources,
        }

    @staticmethod
    def _batch_chunks(
        chunks: List[Dict[str, Any]],
        max_chars: int,
    ) -> List[List[Dict[str, Any]]]:
        batches: List[List[Dict[str, Any]]] = []
        current_batch: List[Dict[str, Any]] = []
        current_len = 0

        for chunk in chunks:
            text_len = len(chunk["text"])
            if current_batch and (current_len + text_len > max_chars):
                batches.append(current_batch)
                current_batch = []
                current_len = 0
            current_batch.append(chunk)
            current_len += text_len

        if current_batch:
            batches.append(current_batch)
        return batches

    def summarize(self, video_id: str) -> Dict[str, Any]:
        clean_id = video_id.strip()
        if not clean_id:
            raise InvalidInputError("video_id must not be empty.")

        if not self.video_exists(clean_id):
            raise VideoNotFoundError(f"Video '{clean_id}' is not indexed yet.")

        raw = self.vectorstore.get(
            where={"video_id": clean_id},
            include=["documents", "metadatas"],
        )
        documents = raw.get("documents") or []
        metadatas = raw.get("metadatas") or []

        chunks: List[Dict[str, Any]] = []
        for text, meta in zip(documents, metadatas):
            meta = meta or {}
            start_t = float(meta.get("start_time", 0.0))
            end_t = float(meta.get("end_time", start_t))
            chunks.append(
                {
                    "text": text,
                    "start_time": start_t,
                    "end_time": end_t,
                }
            )

        chunks.sort(key=lambda c: c["start_time"])
        batches = self._batch_chunks(chunks, self.max_batch_chars)

        intermediate_summaries: List[str] = []
        for batch in batches:
            batch_text = "\n".join(
                f"[{c['start_time']:.1f}s - {c['end_time']:.1f}s] {c['text']}"
                for c in batch
            )
            map_prompt = (
                "Summarize the key points of this YouTube transcript section concisely "
                "using only the provided text:\n\n"
                f"{batch_text}\n\nSection summary:"
            )
            map_resp = self.llm.invoke(map_prompt)
            part = (map_resp.content if hasattr(map_resp, "content") else str(map_resp)).strip()
            if part:
                intermediate_summaries.append(part)

        if not intermediate_summaries:
            raise ServiceUnavailableError("LLM returned an empty summary. Please try again.")

        if len(intermediate_summaries) == 1:
            final_summary = intermediate_summaries[0]
        else:
            reduce_prompt = (
                "Combine the following section summaries into one clear, coherent summary "
                "of the video:\n\n"
                + "\n\n".join(intermediate_summaries)
                + "\n\nFinal summary:"
            )
            reduce_resp = self.llm.invoke(reduce_prompt)
            final_summary = (
                reduce_resp.content if hasattr(reduce_resp, "content") else str(reduce_resp)
            ).strip()
            if not final_summary:
                final_summary = "\n\n".join(intermediate_summaries)

        # Ground key moments directly in actual sorted source chunks
        step = max(1, len(chunks) // 5)
        key_moments = []
        for c in chunks[::step][:5]:
            snippet = c["text"].strip()
            if len(snippet) > 160:
                snippet = snippet[:157].rstrip() + "..."
            key_moments.append(
                {
                    "start_time": c["start_time"],
                    "end_time": c["end_time"],
                    "text": snippet,
                }
            )

        return {
            "video_id": clean_id,
            "summary": final_summary,
            "key_moments": key_moments,
        }
