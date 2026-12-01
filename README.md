# AskMyPdf: Production-Grade RAG Backend & Semantic Document Engine

AskMyPdf was built from first principles as a hands-on, zero-black-box implementation of a production-ready Retrieval-Augmented Generation (RAG) backend without relying on abstracted orchestration frameworks like LangChain or LlamaIndex.

PDFs are securely uploaded, validated, parsed page-by-page using PyMuPDF, split with a recursive character chunker, embedded locally via Sentence-Transformers, and indexed in FAISS for fast cosine similarity search. When a user queries their documents, retrieved semantic chunks are enriched via **Neighbor Expansion**, passed through an exponential-backoff LLM client (Groq / OpenAI-compatible), and synthesized into an accurate, grounded answer with strict user data isolation.

Every uploaded PDF also gets a short auto-generated summary, stored with the document, which lets chat answer broad questions ("What is this PDF about?") as well as specific ones. A web UI served from the same FastAPI app provides login, drag-and-drop upload, a document library with summaries, chat with clickable page citations, and semantic search.

> [!NOTE]
> **Project Status: Complete and deployed**  
> This repository contains the complete backend API, a web frontend served by FastAPI itself, document summaries, and the end-to-end integration test suite (Phases 1–7).  
> **Live Deployment (Render):** [https://adkmypdf.onrender.com](https://adkmypdf.onrender.com) · [Swagger API Docs](https://adkmypdf.onrender.com/docs)  
> Future ideas, not yet built: a background job queue (Celery/Redis) for very large uploads, and database migrations with Alembic.

---

## Architecture Diagram

```mermaid
flowchart TD
    User(["👤 Authenticated User"])

    subgraph ClientLayer["Client & Consumers (In Progress / API)"]
        APIClient["REST Client / Swagger UI<br/><code>http://localhost:8000/docs</code>"]
    end

    subgraph Backend["FastAPI Backend (app/)"]
        App["FastAPI Engine & Middleware<br/><code>app/main.py</code> · <code>logging_config.py</code>"]

        subgraph SecurityModule["Auth & Security"]
            Auth["Argon2id & JWT Auth<br/><code>app/api/auth.py</code> · <code>security/auth.py</code>"]
            RateLimit["Sliding Window Rate Limiter<br/><code>app/core/rate_limit.py</code>"]
        end

        subgraph IngestionFlow["Document Ingestion Pipeline"]
            DocUpload["Upload & Validation<br/><code>app/api/documents.py</code>"]
            Parser["PDF Extraction<br/><code>PyMuPDF / pdf_processor.py</code>"]
            Chunker["Recursive Chunking<br/><code>chunker.py (700/150)</code>"]
        end

        subgraph RAGFlow["RAG & Chat Pipeline"]
            Search["Semantic Search<br/><code>app/api/search.py</code> · <code>retrieval.py</code>"]
            Neighbor["Neighbor Expansion<br/><code>app/services/rag_service.py</code>"]
            LLMClient["LLM Client + Retry<br/><code>llm_client.py</code>"]
        end
    end

    subgraph LocalModels["Local ML Engine"]
        STEmbeddings["Sentence-Transformers<br/><code>all-MiniLM-L6-v2 (384-dim)</code>"]
        FAISSIndex["FAISS Vector Store<br/><code>IndexFlatIP (Cosine)</code>"]
    end

    subgraph ExternalAI["External AI Services"]
        GroqLLM["Groq / OpenAI LLM<br/><code>openai/gpt-oss-120b</code>"]
    end

    subgraph Persistence["Storage Layer"]
        SQLite[("SQLite Database<br/><code>storage/app.db</code>")]
        PDFStore[("Local Disk Files<br/><code>storage/uploads/&lt;user_id&gt;/</code>")]
        IndexStore[("Index Files<br/><code>storage/indexes/&lt;doc_id&gt;.index</code>")]
    end

    %% User & Client Flows
    User -->|"Bearer Token / Requests"| APIClient
    APIClient -->|"HTTP REST API"| App
    App --> RateLimit
    RateLimit --> Auth

    %% Document Ingestion Flow
    App -->|"POST /documents/upload"| DocUpload
    DocUpload -->|"Stream file (<= 20MB, <= 150 pgs)"| PDFStore
    DocUpload -->|"Extract text & pages"| Parser
    Parser -->|"Page text"| Chunker
    Chunker -->|"Text chunks"| STEmbeddings
    STEmbeddings -->|"Dense 384-dim vectors"| FAISSIndex
    FAISSIndex -->|"Serialize to disk"| IndexStore
    DocUpload -->|"Save user doc & chunk metadata"| SQLite

    %% Retrieval & Chat Flow
    App -->|"POST /chat or /search"| Search
    Search -->|"Embed user question"| STEmbeddings
    Search -->|"Vector similarity search"| FAISSIndex
    FAISSIndex -->|"Top-K matches (Score >= 0.25)"| Search
    Search -->|"Top chunks"| Neighbor
    Neighbor -->|"Fetch contiguous chunk +/- 1"| SQLite
    Neighbor -->|"Expanded context + question"| LLMClient
    LLMClient -->|"API call with exponential backoff"| GroqLLM
    GroqLLM -->|"Grounded answer"| App
    App -->|"Synthesized response + source citations"| APIClient
```

---

## Features

- **Full-Stack Web Interface (`/`):** Served directly by FastAPI with an editorial landing page and a sage-green glassmorphic workspace featuring login/register modals, a drag-and-drop PDF upload dropzone with live progress bar, document library, chat view, and semantic search tab.
- **Zero-Black-Box RAG Pipeline:** Built from first principles without LangChain or LlamaIndex—page-by-page extraction with PyMuPDF, recursive character chunking (`700` chars / `150` overlap), local 384-dim `all-MiniLM-L6-v2` embeddings, and per-document FAISS `IndexFlatIP` cosine similarity search.
- **Grounded Answers & Clickable Page Citations:** Every factual answer cites numbered source excerpts (`[1]`, `[2]`), rendered in the UI as clickable citation pills that expand the exact page text; questions lacking sufficient evidence are explicitly refused (`INSUFFICIENT_EVIDENCE`).
- **Neighbor Chunk Expansion:** Automatically fetches succeeding adjacent chunks (`chunk_index + 1`) for top matches so answers preserve complete thoughts across chunk boundaries.
- **Automatic PDF Summaries:** Generates a 5–8 sentence overview from evenly sampled chunks on upload (`app/services/summarizer.py`), stored per document, displayed behind a **Summary** toggle in the library, and used to answer broad document-level questions.
- **Single-Document or Library-Wide Scoping:** Click any PDF in the library to scope chat and semantic search strictly to that document, or clear selection to query across all your uploaded documents.
- **Direct Semantic Vector Search (`/search`):** Dedicated search endpoint and UI tab returning ranked excerpts, page numbers, and similarity percentages (`MIN_SCORE=0.25`).
- **Multi-Tenant Document Management (`/documents`):** Register/login accounts, stream-validated PDF uploads (up to 20 MB and 150 pages), chunk inspection, and clean deletion of both PDFs and FAISS vector indexes.
- **Resilient LLM Integration:** Connects to Groq (`openai/gpt-oss-120b`) or any OpenAI-compatible API with automatic exponential backoff retries on `429`, `5xx`, and timeout errors.

---

## Security

- ✅ **Server-side API keys & secrets:** `LLM_API_KEY` and `JWT_SECRET_KEY` are loaded via `pydantic-settings` on the backend and never exposed to the browser.
- ✅ **Multi-tenant query-level data isolation:** Every `/documents`, `/search`, and `/chat` query scopes records to `Document.owner_id == current_user.id` and isolates files under `storage/uploads/<user_id>/`, returning `404` for unauthorized access.
- ✅ **Argon2id hashing & timing equalization:** Passwords are hashed with memory-hard Argon2id (`pwdlib`) and verified in constant time (running a dummy hash check on nonexistent emails to prevent timing-based user enumeration).
- ✅ **Upload validation & AI prompt guardrails:** Streams PDF uploads while verifying `%PDF-` magic bytes, 20 MB size limits, and 150-page caps; validates chat/search inputs (`1–1000` chars); strips `<context>` and `<overview>` XML tags from document text and instructs the LLM to treat retrieved text as untrusted data.
- ✅ **Sliding-window rate limiting:** Protects `POST /documents` uploads (`10` requests per 60-second window per user) with `429 Too Many Requests` and `Retry-After` headers (`app/core/rate_limit.py`).
- ✅ **CORS & privacy-safe request tracing:** FastAPI `CORSMiddleware` configured in `app/main.py`, with UUIDv4 `X-Request-ID` logging that records status and latency without logging chat questions or document excerpts.

---

## How AskMyPdf Works

AskMyPdf is architected around six core engineering subsystems:

### 1. User Authentication & Multi-Tenant Isolation (Phase 2)
- **Password Hashing:** Uses state-of-the-art **Argon2id** via `pwdlib` with memory-hard parameters resistant to GPU cracking.
- **Stateless Session:** Issues standard HS256 JWT bearer tokens with configurable expiration.
- **Timing Equalization:** Constant-time password verification prevents timing side-channel attacks; nonexistent users run a dummy hash verification to keep response times identical.
- **Ownership Enforcement:** All document records, FAISS index lookups, and chunk metadata queries are scoped to `current_user.id` at the database query level, returning 404 for unauthorized accesses.

### 2. Document Ingestion & Validation (Phase 3)
- **Streamed Uploads:** Uploaded files are streamed to disk chunks to prevent memory spikes on large uploads.
- **PDF Signature Check:** Verifies magic bytes (`%PDF-`) to reject renamed binaries or malicious file extensions.
- **PyMuPDF Parsing:** Extracts clean text per page while preserving page numbers.
- **Page Capping:** Limits PDFs to 150 pages (`MAX_PDF_PAGES=150`) to maintain deterministic request latency during single-request processing.

### 3. Recursive Character Chunking (Phase 3)
- Splitting happens per-page using a hierarchical character-based recursive chunker (`app/services/chunker.py`).
- Defaults: target chunk size of 700 characters with 150-character sliding overlap.
- Splits cleanly on paragraph breaks (`\n\n`), newlines (`\n`), and spaces (` `) before falling back to hard character boundaries, preventing broken sentences.

### 4. Local Vector Embeddings & FAISS Indexing (Phase 4)
- **Zero Cloud API Costs:** Chunks are embedded locally using `sentence-transformers` (`all-MiniLM-L6-v2`), generating normalized 384-dimensional dense vectors.
- **FAISS Engine:** Vectors are indexed in an in-memory `IndexFlatIP` (Inner Product). Since vectors are L2-normalized upon entry, inner product equals cosine similarity.
- **Disk Persistence:** Each document's vector index is saved under `storage/indexes/<doc_id>.index`, enabling per-document modularity and clean deletion.

### 5. Semantic Retrieval & Neighbor Expansion (Phase 5 & 5.1)
- **Similarity Threshold:** Queries filter out irrelevant results with a configurable cutoff (`MIN_SCORE=0.25`).
- **Neighbor Expansion:** Isolated chunks can lose context that crosses chunk boundaries. After retrieving the top-$K$ best matches, the retrieval engine queries SQLite for the immediate succeeding chunk (`chunk_index + 1`). If adjacent and not already in the match set, it is merged into the prompt context to restore paragraph coherence.

### 6. Grounded LLM Chat, Retry Logic & Rate Limiting (Phase 6)
- **LLM Synthesis:** Communicates with Groq / OpenAI-compatible endpoints (defaulting to `openai/gpt-oss-120b`).
- **Transient Failure Handling:** Automatic exponential backoff retry for transient network glitches, 429 rate limits, and 5xx upstream server errors (`app/services/llm_client.py`).
- **Sliding Window Rate Limiter:** Protects expensive endpoints (`/auth/login`, `/documents/upload`, `/chat`) with an in-memory sliding window limiter (`app/core/rate_limit.py`).
- **Traceability:** Every request receives a unique UUIDv4 `X-Request-ID` logged alongside method, route, duration in milliseconds, and status codes.

---

## Current Status & Roadmap (Why It Is Partial)

| Feature / Area | Status | Notes |
|---|---|---|
| **Core RAG Engine** | ✅ Complete | Recursive chunking, embeddings, FAISS search, neighbor expansion |
| **Authentication & RBAC** | ✅ Complete | Argon2id, JWT, multi-tenant query-level scoping |
| **API Endpoints** | ✅ Complete | Full CRUD for documents, `/auth`, `/search`, `/chat`, `/health`, `/ready` |
| **Test Suite** | ✅ Complete | 133 unit & integration tests passing (`pytest`) |
| **Resilience & Rate Limiting** | ✅ Complete | In-memory sliding window limiter & LLM exponential retry |
| **Frontend UI** | ✅ Complete | Web interface in plain HTML/TailwindCSS/JavaScript, served by FastAPI at `/` |
| **Document Summaries** | ✅ Complete | Summary generated at upload from sampled chunks; used by chat for broad questions |
| **Background Processing** | 🚧 Planned | Offload ingestion of 100+ page PDFs to Celery / Redis background queue |
| **Database Migrations** | 🚧 Planned | Introduce Alembic for schema migrations |
| **Containerization** | ✅ Complete | Dockerfile; image builds and runs locally with `/health` and `/docs` verified |
| **Cloud Deployment** | ✅ Complete | Deployed live on Render at [https://adkmypdf.onrender.com](https://adkmypdf.onrender.com) |

---

## Project Structure

```text
AdkMyPdf/
├── app/
│   ├── api/                          # FastAPI route handlers
│   │   ├── auth.py                   # User registration, login, and profile (/auth)
│   │   ├── chat.py                   # RAG question-answering & grounding (/chat)
│   │   ├── documents.py              # PDF upload, listing, chunks, deletion (/documents)
│   │   └── search.py                 # Direct semantic vector search (/search)
│   ├── core/                         # Configuration and cross-cutting concerns
│   │   ├── config.py                 # Pydantic Settings (.env configuration)
│   │   ├── logging_config.py         # Structured logging and X-Request-ID middleware
│   │   └── rate_limit.py             # Sliding-window in-memory rate limiter
│   ├── db/                           # Database layer
│   │   ├── database.py               # SQLAlchemy engine, sessionmaker, and Base
│   │   └── models.py                 # User, Document, and Chunk ORM models
│   ├── schemas/                      # Pydantic validation schemas
│   │   ├── auth.py                   # Token, login, and user schemas
│   │   ├── chat.py                   # Chat request, citation source & response schemas
│   │   ├── documents.py              # Document and chunk metadata schemas
│   │   └── search.py                 # Search request & result schemas
│   ├── security/                     # Cryptographic operations
│   │   └── auth.py                   # Argon2id hashing & HS256 JWT encode/decode
│   ├── services/                     # Domain services (RAG pipeline)
│   │   ├── chunker.py                # Recursive character text chunker
│   │   ├── embeddings.py             # Sentence-Transformers local embedding model
│   │   ├── llm_client.py             # Groq / OpenAI-compatible client with backoff retry
│   │   ├── pdf_processor.py          # PyMuPDF parser & page/magic-byte validation
│   │   ├── rag_service.py            # Prompt construction, XML tag stripping & grounding
│   │   ├── retrieval.py              # FAISS search & neighbor chunk expansion
│   │   ├── summarizer.py             # Upload-time PDF overview generator
│   │   └── vector_store.py           # FAISS index builder, searcher & disk serializer
│   ├── static/                       # Web UI served directly by FastAPI at /
│   │   ├── app.js                    # Auth, upload, library, chat & search client logic
│   │   ├── hero-bg.jpg               # Editorial landing & workspace background artwork
│   │   └── index.html                # Responsive HTML/TailwindCSS landing & app UI
│   └── main.py                       # FastAPI app setup, CORS, lifespan & static mount
│
├── scripts/                          # Diagnostic & evaluation tools
│   ├── check_chunk_lengths.py        # Chunk size distribution validator
│   ├── eval_chat.py                  # End-to-end question-answer evaluator
│   └── eval_retrieval.py             # Vector retrieval hit-rate evaluator
│
├── tests/                            # Comprehensive test suite (133 tests)
│   ├── conftest.py                   # Test fixtures, DB overrides & mock models
│   ├── test_auth.py                  # Authentication & timing equalization tests
│   ├── test_chat.py                  # Chat endpoint & grounding tests
│   ├── test_chunker.py               # Chunker boundary & overlap tests
│   ├── test_documents.py             # Document upload, streaming & deletion tests
│   ├── test_integration.py           # Full multi-step journey integration tests
│   ├── test_llm_client.py            # LLM API request formatting tests
│   ├── test_llm_retry.py             # Exponential backoff & status code retry tests
│   ├── test_logging.py               # Request ID & logging middleware tests
│   ├── test_neighbor.py              # Neighbor expansion logic tests
│   ├── test_page_limit.py            # PDF page limit rejection tests
│   ├── test_rag_services.py          # Core RAG service tests
│   ├── test_rate_limit.py            # Sliding window limiter tests
│   ├── test_search.py                # Semantic search endpoint tests
│   └── test_vector_store.py          # FAISS vector index serialization tests
│
├── .dockerignore                     # Excludes tests, venv, storage & docs from Docker image
├── .env.example                      # Template environment variable configuration
├── .gitignore                        # Protects .env, storage/, .venv/ and caches
├── DECISIONS.md                      # Architectural Decision Records (D1–D39)
├── Dockerfile                        # Production container image (Python 3.12-slim)
├── pytest.ini                        # Pytest root configuration
├── render.yaml                       # Render Blueprint infrastructure specification
├── requirements.txt                  # Python dependencies
└── runtime.txt                       # Python runtime version pin (python-3.12.6)
```

---

## Technology Stack

| Layer | Technology | Purpose |
|---|---|---|
| **API Framework** | FastAPI + Uvicorn | High-performance asynchronous REST API with OpenAPI documentation |
| **Authentication** | Argon2id (`pwdlib`) + PyJWT | Memory-hard password hashing and stateless Bearer token authorization |
| **PDF Extraction** | PyMuPDF (`fitz`) | High-speed page-by-page text parsing with structural page numbers |
| **Chunking Engine** | Custom Recursive Chunker | Paragraph/sentence boundary-aware text splitting with sliding overlap |
| **Embeddings** | Sentence-Transformers (`all-MiniLM-L6-v2`) | Local 384-dimensional dense semantic embeddings (zero API billing) |
| **Vector Index** | FAISS (`faiss-cpu`) | In-process similarity search using Inner Product / Cosine distance |
| **LLM Generation** | Groq API (`openai/gpt-oss-120b`) | Ultra-fast inference with automatic retry for 429/5xx responses |
| **Metadata Database** | SQLite + SQLAlchemy 2.0 | Multi-tenant storage for users, documents, and chunk references |
| **Security & Limits** | In-memory Sliding Window | Rate limiting on login, upload, and LLM chat endpoints |
| **Testing Suite** | Pytest (133 test cases) | Unit, mock, boundary, and full user journey integration tests |

---

## Setup & Running Locally

### 1. Prerequisites
- Python 3.11+
- A Groq API key ([Groq Cloud Console](https://console.groq.com/)) or any OpenAI-compatible API key.

### 2. Installation
Clone the repository and install dependencies inside a virtual environment:

```bash
# Clone the repository
git clone https://github.com/Shaurya8412/AdkMyPdf.git
cd AdkMyPdf

# Create virtual environment
python -m venv .venv

# Activate virtual environment
# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### 3. Environment Configuration
Create a `.env` file from the provided example:

```bash
cp .env.example .env
```

Configure your `.env` variables:

```ini
DATABASE_URL=sqlite:///./storage/app.db
STORAGE_DIR=storage
JWT_SECRET_KEY=change-to-a-secure-random-secret
ACCESS_TOKEN_EXPIRE_MINUTES=60

# Upload limits
MAX_UPLOAD_MB=20
MAX_PDF_PAGES=150

# RAG & Embeddings
CHUNK_SIZE=700
CHUNK_OVERLAP=150
EMBEDDING_MODEL=all-MiniLM-L6-v2
MIN_SCORE=0.25

# LLM API Settings
LLM_API_KEY=your_groq_api_key_here
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=openai/gpt-oss-120b
LLM_TIMEOUT_SECONDS=30
```

### 4. Running the Application
Start the FastAPI server:

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- **Interactive API Docs (Swagger):** [http://localhost:8000/docs](http://localhost:8000/docs)
- **Alternative Docs (ReDoc):** [http://localhost:8000/redoc](http://localhost:8000/redoc)
- **Liveness Health Check:** `GET http://localhost:8000/health`
- **Readiness Probe:** `GET http://localhost:8000/ready`

---

## Running Tests

AskMyPdf includes a test suite with 133 tests covering unit tests, failure injection, rate limit windows, and full user journey integration flows:

```bash
# Run the entire test suite
pytest

# Run tests with short progress summary
pytest -v

# Run integration tests only
pytest tests/test_integration.py

# Run rate limit & security tests
pytest tests/test_auth.py tests/test_rate_limit.py
```

---

## Deployment

The application is deployed on **[Render](https://adkmypdf.onrender.com)** with automatic deployments from the `main` branch.

### Deploy Your Own on Render
1. Fork this repository
2. Create a new **Web Service** (or **Blueprint** using `render.yaml`) on [Render](https://dashboard.render.com) and connect your forked repo
3. Configure the build and start commands (already pre-defined in `render.yaml`):
   - **Build Command:** `pip install --upgrade pip && pip install torch --index-url https://download.pytorch.org/whl/cpu && pip install -r requirements.txt`
   - **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - **Health Check Path:** `/health`
4. Add required environment variables in the Render dashboard:
   - `JWT_SECRET_KEY` (secure random string)
   - `LLM_API_KEY` (your Groq or OpenAI-compatible API key)
   - `PYTHON_VERSION=3.12.6` (optional: `LLM_BASE_URL`, `LLM_MODEL`)
5. Deploy!

### Docker Setup
```bash
# Build the production image (pre-downloads all-MiniLM-L6-v2)
docker build -t askmypdf .

# Run the container with your .env configuration
docker run -p 8000:8000 --env-file .env askmypdf
```

---

## Architectural Decision Records (ADRs)

Every major engineering decision in AskMyPdf is documented in [DECISIONS.md](DECISIONS.md) with context, alternatives considered, trade-offs, and verification steps. Highlights include:
- **D6 / D7:** Why Argon2id was chosen over bcrypt, and stateless JWT over server-side session cookies.
- **D12 / D13:** PyMuPDF extraction benchmarks and character-based recursive chunking trade-offs.
- **D16:** Synchronous upload processing vs. asynchronous worker queue considerations.
- **D29:** Neighbor expansion design for recovering context across chunk boundaries.
- **D30 / D31:** Exponential backoff retry strategies and sliding-window rate limit defense.
- **D37 / D38 / D39:** FastAPI-served static web UI, upload-time PDF summaries, and document library summary toggles.

---

## Contributing

Contributions are welcome! Please:

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Run the test suite to verify your changes (`pytest`)
4. Commit your changes (`git commit -m 'Add amazing feature'`)
5. Push to the branch (`git push origin feature/amazing-feature`)
6. Open a Pull Request
