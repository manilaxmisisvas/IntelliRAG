# HTTP interface

The base path is `/api/v1`. See [local OpenAPI](http://localhost:8000/api/docs) for typed request and response fields. Except for direct binary uploads, send JSON and the browser's randomly generated X-Session-ID header (64 lowercase hexadecimal characters). Health and system status are public. The cron endpoint uses a separate bearer token. IDs are 32 lowercase hexadecimal characters. Timestamps are Unix milliseconds. Errors contain message and may contain status and retry_after in seconds.

| Method and route | Contract |
|---|---|
| GET /health | Process liveness |
| GET /system/status | Configured flags, requested model, rerank_provider, rerank_model, extensions and maximum MB |
| GET, PATCH /settings | Theme light, dark or system |
| POST /conversations | Optional title. Returns a new conversation |
| GET /conversations | q searches titles and messages. offset selects pages of 30, pinned first |
| GET, PATCH, DELETE /conversations/{id} | Read, rename using title or permanently delete |
| POST /conversations/{id}/pin | Boolean is_pinned |
| GET /conversations/{id}/messages | Chronological messages with sources, scope and rating |
| POST /messages/{id}/feedback | Update rating to 1 or -1 for a completed assistant answer |
| POST /documents/upload | Raw file body with X-File-Name. Returns 202 and the document once extraction finishes |
| GET /documents | Library with state, error and confirmed chunk count |
| GET, DELETE /documents/{id} | Inspect or queue deletion. 202 means cleanup is still pending |
| POST /documents/{id}/retry | Requeue failed work |
| POST /jobs/next | Advance one leased job for this session |
| GET /jobs/cron | Vercel only. Bearer CRON_SECRET. Advance one global job |
| POST /chat/stream | Fetch a server-sent event stream |

## Upload and chat

Send one document per POST as raw bytes, with X-Session-ID, a URL-encoded UTF-8 X-File-Name, the file MIME type as Content-Type and the exact Content-Length. Browsers set Content-Length automatically when sending a File. All other request bodies use JSON. The server checks the body against the max_mb value in system/status. A duplicate returns 409. Extraction errors require another upload. After 202, drive jobs until the document is completed. Retry failed indexing with the retry route.

Use an empty document_ids list for all indexed files or specify their IDs. For general chat, set mode to general and omit IDs.

```json
{
  "conversation_id":"0123456789abcdef0123456789abcdef",
  "question":"What did the report conclude?",
  "mode":"documents",
  "document_ids":[]
}
```

Each UTF-8 frame has an event line and a JSON data line, then a blank line. HTTP failures can occur before the first frame. After streaming begins, listen for a terminal done or error event. A disconnected stream with neither is incomplete.

| Event | Fields |
|---|---|
| status | stage and message. Stages include retrieval, reranking, degraded and generation |
| token | text to append |
| sources | sources array with position, filename, page_number (0 when unavailable), section_heading, source_excerpt, IDs and score |
| done | message_id and completed status |
| error | message, status and optional retry_after |

The reference [1] points to source position 1. Only cited passages are returned. Stop aborts the fetch. Retry sends the question again and can create another user turn. Feedback and copy actions are unavailable for unfinished answers.
