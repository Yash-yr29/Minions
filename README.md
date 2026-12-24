# Minions

> **Your AI-powered companion for understanding YouTube videos.**

![Manifest V3](https://img.shields.io/badge/Chrome%20Extension-Manifest%20V3-4285F4?logo=googlechrome&logoColor=white)
![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?logo=fastapi&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![ChromaDB](https://img.shields.io/badge/Vector%20Store-ChromaDB-FF6F00)
![Ollama](https://img.shields.io/badge/Embeddings-Ollama%20nomic--embed--text-000000)
![OpenRouter](https://img.shields.io/badge/LLM-OpenRouter-7B5CF0)

Minions is a Manifest V3 Chrome Extension paired with a local FastAPI Retrieval-Augmented Generation (RAG) backend. It embeds a floating assistant directly inside YouTube watch pages so users can ask context-grounded questions, generate structured video summaries, and maintain per-video conversation history without leaving YouTube.

---

## Table of Contents

- [Project Overview](#project-overview)
- [Key Features](#key-features)
- [Architecture](#architecture)
- [Technology Stack](#technology-stack)
- [Project Directory Structure](#project-directory-structure)
- [Installation and Setup (Windows)](#installation-and-setup-windows)
- [Environment Variables](#environment-variables)
- [Backend API Documentation](#backend-api-documentation)
- [RAG Pipeline Explanation](#rag-pipeline-explanation)
- [Request Lifecycle](#request-lifecycle)
- [Configuration and Model Details](#configuration-and-model-details)
- [Security and Guardrails](#security-and-guardrails)
- [Testing](#testing)
- [Current Limitations](#current-limitations)
- [Future Roadmap](#future-roadmap)
- [Contributing and License](#contributing-and-license)

---

## Project Overview

Watching long technical lectures, tutorials, and conference talks on YouTube makes it difficult to locate specific explanations or review complex concepts quickly.

**Minions** solves this by:
1. Detecting the active YouTube video directly from the watch page.
2. Indexing the video's transcript into a persistent vector database on demand.
3. Answering questions using **Hybrid Retrieval** (ChromaDB semantic search + BM25 keyword scoring) and **Query Routing** (`VIDEO_ONLY`, `GENERAL_KNOWLEDGE`, `HYBRID`).
4. Streaming responses word-by-word via Server-Sent Events (SSE) into an isolated floating panel inside YouTube, while persisting per-video conversation history in SQLite.

---

## Key Features

### Implemented
- **Floating Chrome Extension UI (Manifest V3)**: Injected as an extension-owned `<iframe>` on `https://www.youtube.com/*`, toggled via the browser toolbar icon with expand, minimize, and close controls.
- **YouTube SPA Detection**: Detects `video_id`, URL, title, channel, thumbnail, and playback time, and updates automatically across YouTube single-page navigation (`yt-navigate-finish`, `yt-page-data-updated`, `popstate`).
- **On-Demand Transcript Ingestion**: Fetches English/Hindi transcripts via `youtube-transcript-api`, caches raw transcripts locally (`cache/transcripts/`), chunks them with preserved `start_time`/`end_time` metadata, and deduplicates chunks using deterministic SHA-256 IDs.
- **Hybrid Retrieval (Semantic + BM25 RRF)**: Combines ChromaDB vector similarity (`nomic-embed-text`) with pure-Python BM25 keyword ranking using Reciprocal Rank Fusion, strictly filtered by `video_id`.
- **Intelligent Query Router**: Classifies queries into `VIDEO_ONLY`, `GENERAL_KNOWLEDGE`, or `HYBRID` using deterministic fast-path rules and a structured LLM fallback for ambiguous or follow-up questions.
- **Persistent Conversation Memory**: Stores per-video sessions (`session_id` UUID mapped to `video_id`) in SQLite (`backend/data/conversations.db`), restoring history on panel reopen while isolating conversations across videos.
- **Real-Time SSE Streaming**: Streams tokens from `POST /api/v1/chat/stream` through a long-lived Manifest V3 Port into the panel UI with safe DOM rendering (`**bold**`, `` `inline code` ``, and bullet lists).
- **Hierarchical Batched Summarization**: Summarizes short and multi-hour transcripts via map-reduce batching (`POST /api/v1/summary`) with grounded key moments.
- **Security & Reliability Guardrails**: Strict Pydantic input validation, `SystemMessage`/`HumanMessage` untrusted-transcript isolation, per-`video_id` ingestion locks, summary batch caps, and sliding-window rate limiting.
- **SQLite Summary Cache**: Caches generated summaries and key moments per `video_id` in `backend/data/conversations.db` so repeat summaries return instantaneously with zero extra LLM calls.
- **In-Memory BM25 Corpus Cache**: Caches tokenized per-video chunk corpora in `HybridRetriever` (invalidated automatically when new chunks are ingested).
- **Request Cancellation on Video Switch**: Aborts in-flight backend `fetch()` requests immediately when navigating to a different YouTube video.
- **GitHub Actions CI**: Automated syntax checks (`py_compile`, `node --check`), `manifest.json` check, `pytest`, and offline evaluation in `.github/workflows/ci.yml`.

### Planned
- Automatic clickable inline timestamp chips (`[MM:SS]`) parsed from streamed prose.
- Cross-encoder / neural reranking on retrieved chunks.
- Automated RAG retrieval/faithfulness evaluation metrics.
- Multi-user authentication and distributed rate limiting.

---

## Architecture

### Query & Streaming Chat Flow

```mermaid
flowchart LR
    YT["YouTube Watch Page"] --> CS["content.js (SPA & Video Detection)"]
    UI["panel.html / panel.js (Extension Iframe)"] <-->|"postMessage (Strict Origin)"| CS
    CS <-->|"MV3 Port + 15s Keepalive"| BG["background.js (Service Worker)"]
    BG -->|"HTTP / SSE (127.0.0.1:8000)"| API["FastAPI (backend/app.py)"]
    API --> SVC["RAGService (backend/rag_service.py)"]
    SVC --> MEM["SQLite Memory (backend/memory.py)"]
    SVC --> RT["Query Router (backend/router.py)"]
    RT -->|"VIDEO_ONLY / HYBRID"| HYB["HybridRetriever (ChromaDB + BM25 RRF)"]
    HYB --> OLL["Ollama (nomic-embed-text)"]
    SVC --> LLM["OpenRouter (ChatOpenAI)"]
    LLM -->|"Streamed Tokens"| API
```

### Transcript Ingestion & Indexing Pipeline

```mermaid
flowchart LR
    URL["YouTube URL"] --> EX["extract_video_id (ingestion/YT.py)"]
    EX --> CACHE["Transcript Cache Check (ingestion/cache.py)"]
    CACHE -->|"Cache Miss"| YTAPI["YouTubeTranscriptApi (en, hi)"]
    CACHE -->|"Cache Hit"| DOCS["LangChain Documents + Timestamps"]
    YTAPI --> DOCS
    DOCS --> CHUNK["split_documents (1000 chars, 200 overlap)"]
    CHUNK --> EMB["OllamaEmbeddings (nomic-embed-text)"]
    EMB --> CHROMA["ChromaDB Persistent Collection (./chroma_db)"]
```

---

## Technology Stack

| Technology | Role in Minions |
| :--- | :--- |
| **HTML, CSS, JavaScript** | Floating assistant UI (`panel.html`, `panel.css`, `panel.js`) with frosted-glass styling and safe DOM rendering |
| **Chrome Extension (Manifest V3)** | Toolbar toggle, YouTube page integration (`content.js`), and background API/SSE proxy (`background.js`) |
| **Python 3.13** | Backend runtime for the RAG pipeline, FastAPI server, and test suite |
| **FastAPI & Uvicorn** | Local REST and SSE streaming server (`http://127.0.0.1:8000`) with Pydantic v2 validation |
| **LangChain** | Document abstraction, `SystemMessage`/`HumanMessage` prompts, `ChatOpenAI`, `OllamaEmbeddings`, and `Chroma` integration |
| **YouTube Transcript API** | Extracts timestamped English/Hindi transcript segments |
| **Ollama (`nomic-embed-text`)** | Local embedding model generating 768-dimensional vectors for transcript chunks and queries |
| **ChromaDB** | Persistent local vector database (`./chroma_db`, collection `youtube_rag`) |
| **OpenRouter (`openrouter/auto`)** | LLM provider for query routing/rewriting, chat responses, and map-reduce summarization |
| **SQLite (`sqlite3`)** | Built-in relational database (`backend/data/conversations.db`) for video-scoped conversation memory |

---

## Project Directory Structure

```text
5.RAGGGGGGG/
├── backend/
│   ├── __init__.py
│   ├── app.py                # FastAPI routes, SSE endpoint, rate limiter, error mapping
│   ├── memory.py             # SQLite ConversationStore (conversations & messages tables)
│   ├── rag_service.py        # RAGService: ingestion lock, chat, streaming, batched summary
│   ├── retriever.py          # HybridRetriever: ChromaDB semantic + pure-Python BM25 RRF
│   ├── router.py             # QueryRouter: deterministic + structured LLM follow-up/routing
│   ├── schemas.py            # Pydantic request/response models & input/timestamp validators
│   └── data/                 # Auto-created SQLite storage (conversations.db)
├── embeddings/
│   └── embed_model.py        # OllamaEmbeddings configuration (nomic-embed-text)
├── ingestion/
│   ├── __init__.py
│   ├── YT.py                 # Video ID extraction, cached transcript fetch, Document creation
│   ├── cache.py              # Local JSON transcript cache (cache/transcripts/)
│   └── chunker.py            # Timestamp-preserving text splitter (1000 chars, 200 overlap)
├── vectorstore/
│   ├── chroma_store.py       # Persistent ChromaDB connection & batched deduplicated storage
│   └── document_ids.py       # Deterministic SHA-256 chunk ID generator
├── extension/
│   ├── manifest.json         # Manifest V3 configuration & YouTube/localhost host permissions
│   ├── background.js         # Service worker: toolbar toggle & SSE/REST proxy
│   ├── content.js            # YouTube SPA observer, iframe injector, Port/postMessage bridge
│   ├── panel.html            # Extension iframe document
│   ├── panel.css             # Isolated panel styles
│   └── panel.js              # Session management, streaming UI, safe Markdown/code rendering
├── tests/
│   └── test_minions.py       # Pytest unit & API guardrail tests (mocked LLM/ChromaDB)
├── main.py                   # Original standalone CLI ingestion script
├── requirements.txt          # Pinned Python dependencies
└── README.md                 # Project documentation
```

---

## Installation and Setup (Windows)

### 1. Clone the Repository
```powershell
git clone <your-repository-url>
cd 5.RAGGGGGGG
```

### 2. Create and Activate a Virtual Environment
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 3. Install Python Dependencies
```powershell
pip install -r requirements.txt
```

### 4. Install Ollama and Pull the Embedding Model
Download and install Ollama from [ollama.com](https://ollama.com), ensure the Ollama service is running, and pull the embedding model:
```powershell
ollama pull nomic-embed-text:latest
```

### 5. Configure Environment Variables
Create a `.env` file in the project root (see [Environment Variables](#environment-variables)).

### 6. Start the FastAPI Backend
```powershell
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000 --reload
```
Interactive Swagger documentation is available at `http://127.0.0.1:8000/docs`.

### 7. Load the Chrome Extension
1. Open Chrome and navigate to `chrome://extensions/`.
2. Enable **Developer mode** (top-right toggle).
3. Click **Load unpacked**.
4. Select the `extension/` folder inside the repository.
5. Open any YouTube watch page (`https://www.youtube.com/watch?v=...`) and click the **Minions** toolbar icon.

---

## Environment Variables

Copy `.env.example` to `.env` at the project root and add your OpenRouter API key:

```env
OPENROUTER_API_KEY=your_api_key_here
# Optional: override the default OpenRouter model (e.g. a specific :free model)
OPENROUTER_MODEL=openrouter/auto
```

- `OPENROUTER_API_KEY` is required by `RAGService` in `backend/rag_service.py` and `main.py` to authenticate requests to `https://openrouter.ai/api/v1`.
- `OPENROUTER_MODEL` is optional (defaults to `openrouter/auto`).
- Never commit `.env` or `backend/data/` to version control (both are excluded in `.gitignore`).

---

## Backend API Documentation

Base URL: `http://127.0.0.1:8000` | Swagger UI: `http://127.0.0.1:8000/docs`

### `GET /health`
Verifies backend initialization and ChromaDB readiness (exempt from rate limits).
- **200 Response**:
```json
{
  "status": "ok",
  "vectorstore": "ready"
}
```
- **503**: Vectorstore or RAG service is not ready.

### `POST /api/v1/videos/ingest`
Extracts, caches, chunks, embeds, and stores a YouTube video's transcript in ChromaDB.
- **Request Body**:
```json
{
  "video_url": "https://www.youtube.com/watch?v=EzYaFF7ahKw"
}
```
- **200 Response**:
```json
{
  "video_id": "EzYaFF7ahKw",
  "added": 78,
  "skipped": 0,
  "total": 78
}
```
- **Errors**: `400` (invalid URL or unavailable transcript), `422` (non-YouTube host/invalid schema), `429` (rate limit), `503` (dependency unavailable).

### `POST /api/v1/chat`
Routes the question, resolves follow-ups using conversation history, conditionally retrieves video chunks, and returns a complete JSON response.
- **Request Body**:
```json
{
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "video_id": "EzYaFF7ahKw",
  "question": "What does the speaker say about tool calling?",
  "top_k": 4
}
```
*(Note: `session_id` is optional; if omitted, the backend creates and returns a new UUID.)*
- **200 Response**:
```json
{
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "video_id": "EzYaFF7ahKw",
  "route": "VIDEO_ONLY",
  "question": "What does the speaker say about tool calling?",
  "rewritten_question": "What does the speaker say about tool calling?",
  "answer": "- Tool calling connects a Python function or tool to an LLM...",
  "sources": [
    {
      "text": "Retrieved transcript excerpt...",
      "start_time": 120.5,
      "end_time": 145.0
    }
  ]
}
```
- **Errors**: `400` (cross-video session mismatch or invalid input), `404` (video not indexed), `422` (invalid schema), `429` (rate limit), `503` (empty LLM response or service unavailable).

### `POST /api/v1/chat/stream`
Same request schema as `/api/v1/chat`, returning `text/event-stream` SSE events (`meta`, `token`, `done`, or `error`).

### `POST /api/v1/summary`
Generates a hierarchical map-reduce summary and grounded key moments for an indexed video.
- **Request Body**:
```json
{
  "video_id": "EzYaFF7ahKw"
}
```
- **200 Response**:
```json
{
  "video_id": "EzYaFF7ahKw",
  "summary": "- Key takeaway 1...",
  "key_moments": [
    {
      "start_time": 0.0,
      "end_time": 45.0,
      "text": "Introductory transcript snippet..."
    }
  ]
}
```
- **Errors**: `400` (exceeds `max_map_batches`), `402` (OpenRouter credit/in-flight limit), `404` (video not indexed), `422` (invalid schema), `429` (rate limit).

### `GET /api/v1/conversations/{session_id}?video_id=VIDEO_ID`
Loads ordered conversation history for a session after validating video ownership.
- **200 Response**:
```json
{
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "video_id": "EzYaFF7ahKw",
  "messages": [
    {
      "message_id": 1,
      "role": "user",
      "content": "What is RAG?",
      "route": "GENERAL_KNOWLEDGE",
      "sources": [],
      "created_at": "2026-12-17T12:00:00+00:00"
    }
  ]
}
```
- **Errors**: `400` (session belongs to a different `video_id`).

---

## RAG Pipeline Explanation

1. **Transcript Extraction (`ingestion/YT.py`)**: `extract_video_id()` extracts the 11-character ID, checks `ingestion/cache.py`, and fetches `en`/`hi` segments via `YouTubeTranscriptApi` on cache miss.
2. **Document Creation (`ingestion/YT.py`)**: Each segment becomes a LangChain `Document` carrying `video_id`, `start_time`, `end_time`, and `source`.
3. **Chunking (`ingestion/chunker.py`)**: `split_documents()` merges segments into `1,000`-character chunks with `200`-character overlap while updating `end_time` to match the latest segment.
4. **Embedding Generation (`embeddings/embed_model.py`)**: `OllamaEmbeddings` (`nomic-embed-text:latest`, 768-dim, 8192-token input context) embeds each ~250-token chunk.
5. **Vector Storage (`vectorstore/chroma_store.py`)**: `store_video_chunks()` stores chunks in batches of `50` with SHA-256 IDs (`vectorstore/document_ids.py`) to prevent duplicates.
6. **Query Embedding & Hybrid Retrieval (`backend/retriever.py`)**: Semantic search embeds the resolved query via Ollama with `filter={"video_id": clean_id}` so chunks from other videos can never be retrieved, then fuses those results with pure-Python BM25 keyword scores using Reciprocal Rank Fusion.
7. **Context Construction & Answer Generation (`backend/rag_service.py`)**: Retrieved chunks are wrapped in `<untrusted_transcript>` inside `HumanMessage`, paired with route-specific `SystemMessage` instructions, and sent to `ChatOpenAI` on OpenRouter.

---

## Request Lifecycle

1. User opens a YouTube video and clicks the Minions icon (`background.js` → `content.js` `TOGGLE_PANEL`).
2. `content.js` injects the `panel.html` iframe and sends `VIDEO_INFO` (`videoId`, `url`, `title`, `channel`, `thumbnail`).
3. `panel.js` retrieves or creates a UUID `session_id` in `localStorage` (`minions_session_<videoId>`) and loads prior messages via `LOAD_HISTORY`.
4. When the user submits a question, `panel.js` sends `ASK_AI` (`requestId`, `sessionId`, `videoId`, `videoUrl`, `question`) → `content.js` opens a `minions-api` Port → `background.js` calls `POST /api/v1/chat/stream`.
5. If `/api/v1/chat/stream` returns `404` (video not yet indexed), `background.js` automatically calls `POST /api/v1/videos/ingest` and retries `/api/v1/chat/stream`.
6. FastAPI loads recent SQLite history → routes/rewrites via `QueryRouter` → runs `HybridRetriever` (when `VIDEO_ONLY` or `HYBRID`) → streams tokens back to `panel.js` → persists the completed turn to SQLite.

---

## Configuration and Model Details

| Component | Configured Value |
| :--- | :--- |
| **Embedding Model** | `nomic-embed-text:latest` (via local Ollama) |
| **Vector Database** | ChromaDB (`./chroma_db`, collection `youtube_rag`) |
| **LLM Provider & Model** | OpenRouter (`https://openrouter.ai/api/v1`, `model="openrouter/auto"`, `max_tokens=1500`) |
| **Chunking Defaults** | `chunk_size=1000` chars, `chunk_overlap=200` chars, `batch_size=50` |
| **Memory Defaults** | SQLite (`backend/data/conversations.db`), `max_history_exchanges=6`, `max_chars=4000` |
| **Summary Batch Limits** | `max_batch_chars=24000`, `max_map_batches=20`, `max_total_calls=30` |
| **Rate Limits (per IP)** | `chat`: 30/60s, `summary`: 10/60s, `ingest`: 10/60s (`/health` exempt) |
| **Extension Timeouts** | `background.js`: `300s` (5 min) with `15s` Port `PING`; `panel.js`: `310s` |

---

## Security and Guardrails

- **Input Validation (`backend/schemas.py`)**: Enforces 11-char `video_id`, UUID `session_id`, `question` max `2,000` chars, `top_k` `1..20`, and YouTube-only `http`/`https` URLs.
- **Extension Origin Security (`extension/content.js`, `extension/panel.js`)**: Validates `event.source` and exact `chrome-extension://` / `https://www.youtube.com` origins on every `postMessage` (no wildcards).
- **Safe DOM Rendering (`extension/panel.js`)**: Renders answers and streamed markdown via `document.createElement` and `textContent` (no raw `innerHTML` for backend text).
- **Session & Retrieval Isolation**: SQLite sessions are bound to one `video_id` (`400` on mismatch); ChromaDB queries always filter by `video_id`.
- **Prompt Injection Defense**: Uses `SystemMessage`/`HumanMessage` role separation with `<untrusted_transcript>` and `<conversation_history>` delimiters. *(Note: Prompt-injection mitigation reduces risk without censoring transcripts, but no LLM system guarantees complete immunity.)*
- **Concurrency & Cost Controls**: Per-`video_id` `threading.Lock` with refcounted cleanup prevents duplicate parallel ingestion; `max_map_batches` rejects oversized summaries before LLM calls.
- **Rate Limiting**: In-memory sliding-window limiter (`429` + `Retry-After`) suited for single-process local use (not multi-worker production).

---

## Testing

Automated tests live in [tests/test_minions.py](file:///d:/LEARNING/RAG/5.RAGGGGGGG/tests/test_minions.py) and use mocked LLM and ChromaDB instances so they run offline without paid API calls:

```powershell
python -m pytest tests/test_minions.py -v
```

**Covered in `tests/test_minions.py` (9/9 passing in mocked runs):**
- Pure-Python BM25, `HybridRetriever` RRF ranking, and in-memory corpus caching + invalidation.
- Schema validation (`422` on oversized questions, invalid `video_id`, non-YouTube URLs).
- `extract_video_id()` support for `/watch?v=`, `youtu.be/`, and `/shorts/`.
- Word-boundary chunk overlap and strictly advancing `start_time` timestamps across chunks.
- `QueryRouter`, `video_title` opener resolution (`"what is it ??"` → `VIDEO_ONLY`), cross-video `400` isolation, `SystemMessage`/`HumanMessage` separation, and `/api/v1/chat/stream` SSE flow.
- SQLite summary caching (0 LLM calls on repeat summary requests) and `402` credit-limit mapping on `/api/v1/chat`.
- Concurrent same-video ingestion deduplication, `max_map_batches` rejection, `429` rate limiting, and `/health` exemption.

### Evaluation Benchmark

Run the offline benchmark ([eval/evaluate_rag.py](eval/evaluate_rag.py)) to measure deterministic query routing, Hybrid Retrieval vs. simulated Semantic-only misses, and real cached transcript chunking/BM25 latency (when `cache/transcripts/` is present locally):

```powershell
python eval/evaluate_rag.py
```

| Metric | Observed Result |
| :--- | :--- |
| **Query Router Accuracy** (deterministic, incl. typos & `video_title`) | `7/7 (100%)` in `0.51 ms` |
| **Synthetic Semantic-Only Hit@2** (simulated exact-term misses) | `0/3 (0%)` |
| **Hybrid (BM25 + RRF + Rerank) Hit@2** (synthetic corpus) | `3/3 (100%)` in `0.46 ms` |
| **Real Cached Transcript** (`arGk5brPQm8_en-hi.json`) | `39` chunks, `monotonic=True`, `39/39` distinct `start_time` values, BM25 `8.57 ms` |

### Demo

> *Add your 20–30s screen recording GIF or YouTube screenshot here (`![Minions Demo](docs/demo.gif)`).*

**Manual End-to-End Verification:**
1. Start Ollama and FastAPI (`python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000 --reload`).
2. Load `extension/` in `chrome://extensions/` and open a YouTube video.
3. Verify toolbar toggle, SPA navigation updates, live streaming chat, `summary` generation, and conversation restoration after reloading the tab.

---

## Current Limitations

- **Local Dependencies Required**: Requires local FastAPI (`127.0.0.1:8000`) and local Ollama (`127.0.0.1:11434`) to be running.
- **Transcript Availability**: Videos without English or Hindi transcripts cannot be indexed.
- **OpenRouter Credit & Speed Limits**: Sequential map-reduce summarization avoids `402` in-flight credit errors but can take 30–120+ seconds on multi-hour videos; videos exceeding 20 batches (`~480,000` chars) are rejected by `max_map_batches`.
- **Single-Process Rate Limiter**: `SlidingWindowRateLimiter` stores state in memory and is not shared across multiple Uvicorn workers.

---

## Future Roadmap

- Inline clickable timestamp citations (`[MM:SS]`) wired to `SEEK` inside streamed answers.
- Cross-encoder reranking and automated RAGAS / retrieval evaluation scripts.
- Multi-user authentication and Redis-backed distributed rate limiting for cloud deployment.
- Support for additional transcript languages and optional web-research fallback.

---

## Contributing and License

Contributions are welcome via pull requests:
1. Fork the repository and create a feature branch.
2. Run `python -m pytest tests/test_minions.py -v` before submitting changes.
3. Keep `.env`, `chroma_db/`, and `cache/` uncommitted.

**License**: Licensed under the [MIT License](LICENSE).
