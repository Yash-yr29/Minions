# Minions 

**Your AI-powered companion for understanding YouTube videos.**

![Chrome Extension](https://img.shields.io/badge/Chrome%20Extension-Manifest%20V3-4285F4?logo=googlechrome&logoColor=white)
![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?logo=fastapi&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![ChromaDB](https://img.shields.io/badge/Vector%20DB-ChromaDB-FF6F00)
![Ollama](https://img.shields.io/badge/Embeddings-Ollama-000000)
![Tests](https://img.shields.io/badge/Tests-9%2F9%20passed-2ea44f?logo=pytest&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-blue)

Minions is a Chrome extension that brings an AI assistant directly into YouTube. Ask questions about videos, generate summaries of long lectures, and receive context-aware answers without leaving the video.

Built using a local FastAPI backend and a Hybrid RAG pipeline that combines semantic search, keyword retrieval, and LLM-based generation.

---

## 📸 Screenshots

### Video Q&A (Live Streaming)
![Minions Chat](docs/chat.png)

### Video Summary (Map-Reduce + Cached in SQLite)
![Minions Summary](docs/summary.png)

---

## ✨ Features

- **Video Q&A**: Ask questions grounded in the current video's transcript.
- **AI Summaries**: Generate structured summaries of long videos with important moments.
- **Hybrid Retrieval**: Combines ChromaDB semantic search with BM25 keyword search.
- **Live Streaming**: Receive AI responses token-by-token using SSE.
- **Conversation Memory**: Persistent, isolated chat history for each video.
- **Automatic Detection**: Supports YouTube videos and Shorts, including SPA navigation.
- **Long-Video Support**: Bounded hierarchical Map-Reduce summarization.
- **Local Embeddings**: Generate embeddings using Ollama without paid embedding API calls.

---

## 🏗️ Architecture

Minions works through three main stages:

### 1. Video Processing

When a YouTube video is opened, Minions extracts its transcript, divides it into timestamped chunks, generates embeddings using Ollama, and stores them in ChromaDB.

```mermaid
flowchart TD
    A["YouTube Video"] --> B["Extract Transcript"]
    B --> C["Split into Timestamped Chunks"]
    C --> D["Generate Embeddings (Ollama)"]
    D --> E[("ChromaDB")]
```

### 2. Question Answering

When a user asks a question, Minions retrieves relevant transcript chunks using Hybrid Search, sends the context to the LLM, and streams the answer back into YouTube.

```mermaid
flowchart TD
    A["User Question"] --> B["Query Router"]
    B --> C["Hybrid Search"]
    C --> D["Relevant Video Context"]
    D --> E["LLM (OpenRouter)"]
    E --> F["Stream Answer (SSE)"]
    F --> G["YouTube AI Panel"]
```

### 3. Conversation Memory

SQLite stores conversation history and generated summaries separately from the vector database.

```mermaid
flowchart TD
    A["User Conversation"] --> B[("SQLite Database")]
    B --> C["Restore Previous Chat"]
    B --> D["Reuse Cached Summaries"]
```

### Component Responsibilities

| Component | Responsibility |
| :--- | :--- |
| **Chrome Extension** | Displays the AI assistant inside YouTube |
| **FastAPI** | Handles requests and coordinates processing |
| **Query Router** | Determines how a question should be answered |
| **ChromaDB + BM25** | Finds relevant transcript information |
| **Ollama** | Generates local text embeddings |
| **OpenRouter** | Generates AI answers and summaries |
| **SQLite** | Stores conversations and cached summaries |

---

## 🛠️ Technology Stack

| Component | Technology |
| :--- | :--- |
| **Browser Extension** | Chrome Manifest V3 |
| **Frontend** | HTML, CSS, JavaScript |
| **Backend** | Python 3.13, FastAPI |
| **RAG Framework** | LangChain |
| **Embeddings** | Ollama – `nomic-embed-text` |
| **Vector Database** | ChromaDB |
| **Keyword Retrieval** | BM25 |
| **Ranking** | Reciprocal Rank Fusion (RRF) |
| **LLM Provider** | OpenRouter |
| **Conversation Storage** | SQLite |
| **Validation** | Pydantic v2 |
| **Testing** | Pytest |
| **CI** | GitHub Actions |

---

## 🔧 Engineering Challenges Solved

Building Minions involved solving real integration, retrieval, and reliability problems.

| Problem | Solution |
| :--- | :--- |
| Semantic search missing exact technical terms | Hybrid Search using BM25 and vector retrieval |
| Incorrect transcript timestamps | Custom timestamp-preserving chunker |
| Chrome messaging channels closing during long requests | Persistent MV3 Port with keepalive |
| Stale video information during navigation | YouTube SPA event handling |
| Duplicate video indexing | Per-video locking and SHA-256 IDs |
| Excessive LLM credit consumption | Bounded sequential Map-Reduce and token limits |
| Repeated summary generation | SQLite summary caching |
| Question router missing typos and ambiguous follow-ups | Deterministic routing, fuzzy matching, and video-title context |
| YouTube Shorts ingestion failure | Added Shorts URL extraction and cleaned up duplicate transcript-loading code |
| Unsafe extension communication | Strict origin validation and safe DOM rendering |

### Important Engineering Decisions

- **Hybrid Retrieval**: Combines semantic candidates and BM25 keyword results using Reciprocal Rank Fusion, followed by phrase and coverage reranking.
- **Custom Chunking**: Uses word-boundary overlap while preserving advancing transcript timestamps.
- **Streaming**: Uses Server-Sent Events with request cancellation when switching videos.
- **Long-Video Summarization**: Uses sequential Map-Reduce and hierarchical reduction to manage context windows and API limits.
- **Conversation Isolation**: SQLite maintains separate video sessions and validates session ownership.
- **Cost Control**: Local embeddings, caching, bounded token usage, and controlled concurrency reduce unnecessary API consumption.

---

## 📚 What I Learned & Implemented

Building Minions helped me move beyond basic RAG theory and understand how to engineer a complete AI application.

### Retrieval-Augmented Generation
- Document ingestion and preprocessing.
- Text chunking and overlap strategies.
- Embedding generation and vector databases.
- Semantic search and similarity retrieval.
- BM25 keyword retrieval.
- Hybrid Search, RRF, and reranking.

### LLM Engineering
- Prompt construction and message hierarchy.
- Query classification and routing.
- Context management and conversation history.
- Map-Reduce summarization.
- Token limits, API errors, and retry strategies.
- Streaming LLM responses.

### Backend Engineering
- FastAPI and REST API development.
- Pydantic request validation.
- SQLite persistence and caching.
- Concurrency control and synchronization.
- Rate limiting and error handling.

### Chrome Extension Engineering
- Manifest V3 architecture.
- Content scripts and background service workers.
- `iframe`-based UI isolation.
- Cross-context messaging and origin validation.
- Long-lived messaging ports and keepalive.
- SSE streaming and request cancellation.
- YouTube Single Page Application navigation.

### Reliability & Evaluation
- Debugging real API and integration failures.
- Writing automated tests using Pytest.
- Building offline evaluation scripts.
- GitHub Actions CI.
- Secure environment-variable management.

---

## 🚀 Getting Started

### Prerequisites
- Python 3.13
- Google Chrome
- Ollama
- OpenRouter API key

### 1. Clone the Repository
```powershell
git clone <your-repository-url>
cd <repository-folder>
```

### 2. Create a Virtual Environment
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 3. Install Dependencies
```powershell
pip install -r requirements.txt
```

### 4. Configure Ollama
Install Ollama from [ollama.com](https://ollama.com/) and pull the embedding model:
```powershell
ollama pull nomic-embed-text:latest
```
Ensure Ollama is running.

### 5. Configure Environment Variables
```powershell
Copy-Item .env.example .env
```
Add your OpenRouter API key to `.env`:
```env
OPENROUTER_API_KEY=your_api_key
OPENROUTER_MODEL=openrouter/auto
```

### 6. Start the Backend
```powershell
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000 --reload
```
API documentation: `http://127.0.0.1:8000/docs`

### 7. Load the Chrome Extension
1. Open `chrome://extensions/`.
2. Enable **Developer Mode**.
3. Click **Load unpacked**.
4. Select the project's `extension/` directory.
5. Open a YouTube video or Short and launch Minions.

---

## 🧪 Testing & Evaluation

### Automated Tests
```powershell
python -m pytest tests/test_minions.py -v
```
![pytest](https://img.shields.io/badge/pytest-9%2F9%20mocked%20tests%20passed-2ea44f)

Tests cover:
- BM25 retrieval, RRF ranking, and corpus caching.
- Request and URL validation.
- YouTube video and Shorts URL extraction.
- Timestamp-preserving chunking.
- Query routing and video-title context.
- Conversation isolation.
- SSE streaming.
- SQLite summary caching.
- Concurrent ingestion, API limits, and error handling.

### Retrieval Evaluation
```powershell
python eval/evaluate_rag.py
```

| Evaluation | Result |
| :--- | :--- |
| Query routing | `7/7 (100%)` |
| Synthetic semantic-only Hit@2 | `0/3` |
| Synthetic hybrid Hit@2 | `3/3` |
| Real transcript timestamp validation | `39/39` |

> The synthetic retrieval results demonstrate the benefit of combining keyword and semantic retrieval on the tested corpus. They should not be interpreted as general-purpose retrieval accuracy.

---

## ⚠️ Current Limitations

- Transcript availability depends on supported YouTube captions.
- Current transcript retrieval targets English and Hindi.
- Sequential summarization can be slower for very long videos.
- Embeddings use an English-focused model.
- Backend and vector storage currently run locally.
- A larger labeled multi-video evaluation dataset is still needed.

---

## 🔮 Future Improvements

- Multilingual embeddings using `bge-m3`.
- Optional cross-encoder reranking.
- More comprehensive retrieval and answer-faithfulness evaluation.
- Clickable inline video timestamps.
- Chat export and conversation management.
- Optional cloud deployment and authentication.

---

## 📄 License

This project is licensed under the [MIT License](LICENSE).

---

*Built to explore and engineer practical RAG systems, from transcript ingestion to reliable, context-aware AI conversations.*
