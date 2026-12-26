# Implementation and verification

Each phase gets an implementation check. Live service checks are tracked separately.

- [x] 1. Foundation, contracts, schema and hosting
- [x] 2. Chat, uploads, library, settings and responsive layouts
- [x] 3. Parsers, OCR, chunking, durable ingestion and embeddings
- [x] 4. Hybrid retrieval, reranking and context
- [x] 5. Gemini policy, SSE and cancellation
- [x] 6. Guardrails, failure recovery and rate limits
- [x] 7. Session-scoped API and persistence
- [x] 8. Local integration, build and deployment configuration

## Local verification on December 26, 2026

- Python 3.11.5, 31 passing tests, Ruff checks passed. The requested LangChain Community text parser emits a package retirement warning. Revisit its replacement before upgrading.
- Chrome headless verified desktop and mobile layouts, suggestions, the missing-document error, theme restoration, pinning, renaming, deletion and the library empty state. The 409 for a question without indexed documents is intentional.
- Node 22.23.2, frontend TypeScript and production Vite build passed. Python package consistency passed. The downloaded Python 3.12 Linux dependency wheels total about 302 MB uncompressed before Vercel packaging.
- Gemini chat, Google embedding and Cohere client classes initialized locally without making provider calls. Quota handling and interruption tests exercised the key manager with controlled failures.
- Direct uploads now extract text in memory. Cohere remains optional. The original upload is never retained by IntelliRAG.

## External verification
- [x] Applied Turso migrations 1 and 2, checked all 11 tables, read a temporary conversation over a new connection and verified its deletion. The restarted local API returned HTTP 200 for a conversation list request through the Vite proxy.
- [x] Created the configured 768-dimensional Pinecone index. The live Markdown test verified deduplication, indexing, hybrid search, streamed Gemini answers, persisted citations, feedback and cleanup. Cohere was unconfigured and the app reported degradation.
- [x] Verified Gemini 3.5 Flash-Lite with a short synthetic image transcription and with the live chat endpoint. The old Gemini 2.5 Flash model was rejected for this account.
- [x] Chrome uploaded an in-memory PDF, verified the expected answer and filename citation, restored it after refresh and removed the test records.
- [ ] Verify scanned PDF OCR and legacy Office conversion end to end
- [x] Verified Pinecone BGE on three passages and through the full live chat test without fallback. Local tests cover quota isolation, metadata and invalid responses.
- [ ] Verify backup failover and cancellation with live providers
- [ ] Link GitHub and Vercel, deploy, check logs, streaming, persistence and redeployment
