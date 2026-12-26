# IntelliRAG

**Ask questions across your documents and inspect the passages behind each answer.** IntelliRAG combines semantic search, keyword search and a reranker to find evidence before Gemini writes a response. Answers stream into the chat with numbered references to the source files.

[Open the live app](https://intellirag-eta.vercel.app) &nbsp;•&nbsp; [Try a sample document](docs/sample.md) &nbsp;•&nbsp; [Architecture](docs/architecture.md) &nbsp;•&nbsp; [API reference](docs/api-documentation.md) &nbsp;•&nbsp; [Deployment](docs/deployment.md)

![IntelliRAG showing the document library, upload controls, chat history and suggested questions](docs/images/intellirag.png)

## Try it in a minute

1. Download the fictional [Aurora Observatory guide](docs/sample.md) and open the [live app](https://intellirag-eta.vercel.app).
2. Choose **Upload** or drop the file into the chat. Wait for the document to show **completed**.
3. Ask **How many telescopes are in the main dome?** Expand the source below the answer to check the number against the guide.
4. Try **What happens if the sky is cloudy?** or **Which booking code should a school group use?** These questions exercise paraphrase matching and precise term lookup.

Use non-sensitive files for the demo. The app has no sign-in. This browser holds the identifier used to reopen your library and conversations.

## What you can do

| Feature | How it works |
| --- | --- |
| Search one file or many | Select individual documents, compare several, or search the full indexed library. Switch to **General chat** for questions outside the documents. |
| Inspect the evidence | Expand numbered references to read excerpts with filenames and available page, slide or section details. If retrieval finds too little evidence, the app reports that limitation. |
| Continue a conversation | Ask follow-up questions, search chat titles and messages, pin or rename a thread, and return after a refresh. |
| Work with streamed answers | Follow retrieval and generation status, stop a response, read Markdown tables and highlighted code, copy completed answers and rate them. |
| Manage the library | Track extraction and indexing, detect duplicates by content, retry failed indexing and remove documents with their vectors. |
| Responsive interface | Use the responsive layout with light, dark or system appearance. Each browser profile has its own history. |

## How hybrid retrieval works

```mermaid
flowchart TD
    U[Upload] --> E[Extract text and OCR scanned pages]
    E --> C[Split by page, heading, slide or table]
    C --> T[(Turso checkpoints)]
    T --> I[Generate dense and sparse vectors]
    I --> P[(Pinecone index)]
    Q[Question and recent context] --> D[Dense semantic search]
    Q --> S[Sparse keyword search]
    P --> D
    P --> S
    D --> F[Reciprocal Rank Fusion]
    S --> F
    F --> R[BGE reranking]
    R --> B[Select and number supporting passages]
    B --> G[Gemini Flash-Lite]
    G --> A[Stream answer and citations]
    A --> H[(Turso conversation history)]
```

**Why two searches?** A question about cloudy skies can match a passage about weather conditions even when the phrasing differs. A booking code like `AUR-17` benefits from keyword matching. Each branch searches the same authorized documents independently.

| Stage | Default behavior |
| --- | --- |
| Prepare the question | Validate input, check document ownership and use the previous user topic to clarify short or referential follow-ups. |
| Retrieve | Fetch up to 25 dense matches and 25 sparse matches from the browser session's Pinecone namespace. |
| Fuse | Group matches by chunk ID. Each list contributes `1 / (60 + rank)` using one-based positions. After relevance filtering, keep up to 36 candidates. |
| Rerank | Score the first 25 candidates against the original question with `bge-reranker-v2-m3`. If reranking is unavailable, show a warning and use a stricter filter on the fused results. |
| Build context | Deduplicate passages and select up to 8 within a 7,000-token budget. Assign source numbers before generation. |
| Answer | Stream validated text through server-sent events. Check citation positions, numbers and evidence overlap. Save a completed answer and its cited sources in one transaction. |

The ranking and context limits are configurable in [`.env.example`](.env.example). The [architecture guide](docs/architecture.md) covers scoring, recovery and the limits of grounding checks.

## Technology stack

| Component | Technology | Responsibility |
| --- | --- | --- |
| Browser application | React 19, TypeScript, Vite, Tailwind CSS, shadcn/ui-style components, Radix UI, Lucide | Chat, library, keyboard controls, dialogs and themes. |
| Data and rendering | TanStack Query, Fetch, XMLHttpRequest, React Markdown, remark-gfm, highlight.js | Cache server state, measure upload progress, consume the event stream and render answers. |
| HTTP API | Python, FastAPI, Pydantic, HTTPX | Validate requests, enforce session scope, coordinate provider calls and serve streaming responses. |
| Parsing and chunking | PDFium, Pillow, python-docx, python-pptx, openpyxl, xlrd, Beautiful Soup, LangChain, tiktoken | Extract structured text and split passages with a target of 800 tokens and up to 120 tokens of recursive overlap. |
| Dense embeddings | LangChain Google GenAI and `gemini-embedding-001` | Encode queries and passages as normalized 768-dimensional vectors. |
| Sparse embeddings and search | Pinecone and `pinecone-sparse-english-v0` | Encode weighted terms and serve both retrieval branches from one dot-product index. |
| Reranking | Pinecone-hosted BGE Reranker v2 M3 | Score query-passage relevance with the existing Pinecone key. Cohere is an optional provider. |
| Generation and OCR | `gemini-3.5-flash-lite` through LangChain Google GenAI | Read scanned pages and images, synthesize answers and stream text. A backup key can handle eligible failures before streaming begins. |
| Persistence | Turso via the libSQL HTTP API, SQLite for local development | Store conversations, feedback, source excerpts, preferences, document metadata, extracted chunks and processing checkpoints. |
| Delivery | GitHub Actions and Vercel | Test Python and build the UI in CI. Serve the frontend and FastAPI under one origin and schedule daily job recovery. |

## Documents and privacy

- **Supported files** include PDF, DOCX, PPTX, XLSX, XLS, CSV, TSV, TXT, Markdown, HTML, JSON, XML, RTF, PNG, JPEG and TIFF. Legacy DOC and PPT need an optional Apache Tika server.
- **Upload limits** default to 10 MB locally and 4 MB on Vercel. The default extraction limits are 60 pages or slides, 8 scanned pages or image frames, and 160 chunks per document.
- **Original files** are processed in memory and discarded. Turso retains extracted text and Pinecone stores searchable passages and vectors. Configured AI providers receive the content needed for their tasks. Keep your own originals.
- **Deletion** removes the document's chunks, vectors and saved source excerpts. Previous chat messages remain until you delete their conversation.
- **Access** depends on the browser's anonymous session token. Clearing site data removes your access. Anyone with the token can access that session. Check source excerpts before relying on generated answers.

## Run locally

Use Python 3.11 or 3.12 and Node.js 22.12 or newer. The commands below use PowerShell. On macOS or Linux, activate the environment with `source .venv/bin/activate` and use `cp` to copy the environment template.

```powershell
git clone https://github.com/manilaxmisisvas/IntelliRAG.git
Set-Location IntelliRAG
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

### Configure the services

| Environment variable | When you need it |
| --- | --- |
| `GEMINI_API_KEY_PRIMARY` | General chat, document answers, OCR and embeddings. |
| `PINECONE_API_KEY`, `PINECONE_INDEX_NAME` | Document indexing, both searches and default BGE reranking. |
| `TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN` | Required in production. Leave both empty for local SQLite. |
| `GEMINI_API_KEY_BACKUP`, `GOOGLE_EMBEDDING_API_KEY` | Optional backup and dedicated embedding credentials. |
| `CRON_SECRET`, `FRONTEND_ORIGIN` | Protect the scheduled worker and configure an explicit frontend origin when deploying. |

Follow the [environment guide](docs/environment-setup.md) to obtain keys. Keep them in the root `.env` or server-side deployment settings. Never expose credentials through `VITE_*` variables.

For a **new Pinecone index only**, run `python -m backend.vectors` once and wait for the index to become ready. If using an existing index, verify its 768 dimensions, dot-product metric and embedding model before ingesting data.

### Start the API and frontend

In the activated Python environment, run the migrations and start FastAPI.

```powershell
python -m backend.db
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, start the Vite development server from the repository root.

```powershell
Set-Location frontend
npm ci
npm run dev
```

Open the [local app](http://localhost:5173), [interactive API docs](http://127.0.0.1:8000/api/docs) or [health endpoint](http://127.0.0.1:8000/api/v1/health).

## Tests and deployment

Run the following checks from the repository root with the Python environment active.

```powershell
python -m pip install pytest ruff
python -m pytest -q
python -m ruff check api backend tests
Set-Location frontend
npm run build
```

The [CI workflow](.github/workflows/checks.yml) runs the backend tests and production frontend build. For an end-to-end check, run `python tests/live.py http://localhost:5173` against a configured app. It consumes provider quota and removes its test records. The [browser upload test](tests/browser_upload.py) requires `python -m pip install playwright` and Chrome. It exercises a synthetic PDF and verifies the citation after a refresh.

See the [Vercel deployment guide](docs/deployment.md) for production variables, service limits, verification and recovery. The [HTTP contract](docs/api-documentation.md) describes the upload protocol and streaming events.
