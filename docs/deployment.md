# Deploying to Vercel

## Provisioning

1. Follow [environment setup](environment-setup.md) first. Provision dedicated nonproduction resources for previews. Keep credentials out of Git. Use non-sensitive test files, especially with free model services.
2. Create an empty private GitHub repository. Review `git status --short`, commit the project and push main to that repository. The workflow under .github/workflows runs tests and builds the frontend without cloud credentials.
3. [Import the GitHub repository into Vercel](https://vercel.com/docs/git/vercel-for-github). Use the repository root, framework Other, Node 22 and Fluid Compute. Leave command and output overrides off so vercel.json applies. It installs the locked frontend dependencies, builds frontend/dist and routes /api/* to api/index.py. The function imports backend.main and uses root requirements.txt. Keep backend/encoding and backend/migrations in the upload.
4. Set the names from .env.example in Project Settings → Environment Variables. Set APP_ENV=production, the final HTTPS FRONTEND_ORIGIN, TURSO_DATABASE_URL, TURSO_AUTH_TOKEN, CRON_SECRET, both GEMINI_API_KEY values, PINECONE_API_KEY and RERANK_PROVIDER=pinecone. If the assigned domain changes, update FRONTEND_ORIGIN and redeploy. Preview origins also need an exact matching origin. Do not expose secrets to untrusted pull request builds.
5. Deploy main. Confirm the Python bundle and duration in build logs. Check /api/v1/health and /api/v1/system/status. Check Vercel Cron Jobs for the daily recovery request. Use the browser for prompt queue progress, or run the documented worker for unattended throughput. Never rely on work after an HTTP response.
6. From an activated Python environment run `python tests/live.py https://your-app.vercel.app` against a configured deployment. This consumes real quota, creates a fresh test session, uploads a small document directly, checks duplicate handling, asks a known grounded question, prints SSE timings, verifies citation persistence, updates feedback and requests cleanup. Review Pinecone for cleanup too. Quota failure or degradation of a configured reranker fails the test. A protected preview may require testing from an authorized browser instead.
7. Test direct browser uploads of a PDF, DOCX, CSV, XLS/XLSX, PPTX, Markdown, image and scanned PDF. Inspect page and heading references. Verify Stop on a long response, copy and rating changes, and cross-session isolation in another profile. Redeploy, reopen the original profile, check chat and document persistence, then delete the test data. Check actual primary and independent backup availability in the provider console without deliberately exhausting quotas.

## Plan constraints checked December 26, 2026

| Service | Small-demo constraints |
|---|---|
| [Vercel Hobby](https://vercel.com/pricing) | Personal, non-commercial use. [Function limits](https://vercel.com/docs/functions/limitations) include 300 seconds with Fluid Compute, 2 GB memory and 500 MB uncompressed for Python. IntelliRAG limits direct uploads to 4 MB on Vercel to fit the default 4.5 MB request ceiling. The [cron schedule](https://vercel.com/docs/cron-jobs/usage-and-pricing) is daily with hour-level precision. |
| [Pinecone Starter](https://www.pinecone.io/pricing/) | 2 GB storage with capped reads, writes and inference. The plan includes 500 bge-reranker-v2-m3 requests per month. The listed baseline for pinecone-sparse-english-v0 is 5M tokens monthly. Do not depend on temporary promotional increases. |
| [Turso Free](https://turso.tech/pricing) | 5 GB storage and monthly row-read and write limits. Watch conversation search, extracted chunks and polling. |
| [Gemini](https://ai.google.dev/gemini-api/docs/pricing) | Limited model and region availability. Check [project limits](https://ai.google.dev/gemini-api/docs/rate-limits) for text, embeddings and OCR. Unpaid content may be used for product improvement. |
| Optional [Cohere trial](https://docs.cohere.com/docs/rate-limits) | Evaluation only. 1,000 calls per month and 10 rerank requests per minute at review time. |

Quotas and terms change. The architecture targets small private demos. No paid feature is assumed for the core path where these free plans are available. Legacy conversion, production terms, higher volume or exhausted quotas may require additional infrastructure or billing. Verify eligibility and set budget alerts before sharing a public URL.

## Recovery

If a job stops advancing, inspect the library error, check provider quota, then retry. A crashed worker can hold a lease for up to 330 seconds. Pending deletions and cleanup survive restarts. Run `python -m backend.jobs` with the same production environment to drain a bounded batch. Do not manually delete the SQL records first. That would discard the vector IDs needed for cleanup. Roll back a bad code deployment through Vercel while retaining the same compatible database and index configuration.
