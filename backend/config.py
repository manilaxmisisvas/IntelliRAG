import os
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", hide_input_in_errors=True
    )
    app_env: Literal["development", "production", "test"] = "development"
    frontend_origin: str = ""
    gemini_api_key_primary: str = ""
    gemini_api_key_backup: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    google_embedding_api_key: str = ""
    embedding_model: str = "gemini-embedding-001"
    embedding_dimension: int = Field(768, ge=1, le=3072)
    pinecone_api_key: str = ""
    pinecone_index_name: str = Field("intellirag", pattern=r"^[a-z0-9-]+$")
    pinecone_cloud: str = "aws"
    pinecone_region: str = "us-east-1"
    cohere_api_key: str = ""
    cohere_rerank_model: str = "rerank-v3.5"
    rerank_provider: Literal["pinecone", "cohere", "none"] = "pinecone"
    turso_database_url: str = ""
    turso_auth_token: str = ""
    local_db: str = "dev.sqlite"
    cron_secret: str = ""
    ocr_model: str = "gemini-3.5-flash-lite"
    tika_url: str = ""
    scan_url: str = ""
    max_upload_size_mb: int = Field(10, ge=1, le=32)
    max_pages: int = Field(60, ge=1, le=200)
    max_chunks: int = Field(160, ge=1, le=500)
    chunk_size: int = Field(800, ge=64, le=1200)
    chunk_overlap: int = Field(120, ge=0)
    dense_top_k: int = Field(25, ge=1, le=100)
    sparse_top_k: int = Field(25, ge=1, le=100)
    fusion_k: int = Field(36, ge=1, le=200)
    rerank_k: int = Field(25, ge=1, le=100)
    final_context_k: int = Field(8, ge=1, le=20)
    rrf_constant: int = Field(60, ge=1)
    min_dense_score: float = 0.3
    min_sparse_score: float = 0.1
    min_rerank_score: float = 0.12
    fallback_dense_score: float = 0.55
    context_tokens: int = Field(7000, ge=128, le=32000)
    max_query_length: int = 4000
    max_conversation_history: int = Field(12, ge=0, le=50)
    max_retries: int = Field(2, ge=0, le=4)
    request_timeout_seconds: int = Field(25, ge=1, le=60)
    cooldown_seconds: int = 60
    requests_per_minute: int = 60
    require_citations: bool = True

    @property
    def production(self) -> bool:
        return self.app_env == "production" or bool(os.getenv("VERCEL"))

    @property
    def allowed_origins(self) -> list[str]:
        """Trust only explicit origins and deployment domains supplied by Vercel."""
        origins = {self.frontend_origin.rstrip("/")} if self.frontend_origin else set()
        if os.getenv("VERCEL"):
            hosts = ["VERCEL_URL", "VERCEL_BRANCH_URL"]
            if os.getenv("VERCEL_ENV") == "production":
                hosts.append("VERCEL_PROJECT_PRODUCTION_URL")
            origins.update(
                f"https://{os.environ[key]}" for key in hosts if os.getenv(key)
            )
        if not self.production and not origins:
            origins.add("http://localhost:5173")
        return sorted(origins)

    @property
    def upload_limit_mb(self) -> int:
        # Stay below the default Vercel request ceiling even with binary bodies.
        return (
            min(4, self.max_upload_size_mb)
            if os.getenv("VERCEL")
            else self.max_upload_size_mb
        )

    @property
    def rerank_model(self) -> str | None:
        if self.rerank_provider == "pinecone":
            return "bge-reranker-v2-m3"
        if self.rerank_provider == "cohere":
            return self.cohere_rerank_model
        return None

    @property
    def rerank_enabled(self) -> bool:
        return bool(
            (self.rerank_provider == "pinecone" and self.pinecone_api_key)
            or (self.rerank_provider == "cohere" and self.cohere_api_key)
        )

    def services(self) -> dict[str, bool]:
        return dict(
            gemini=bool(self.gemini_api_key_primary),
            backup=bool(self.gemini_api_key_backup),
            embeddings=bool(
                self.google_embedding_api_key or self.gemini_api_key_primary
            ),
            pinecone=bool(self.pinecone_api_key),
            reranker=self.rerank_enabled,
            turso=bool(self.turso_auth_token and self.turso_database_url),
            legacy_office=bool(self.tika_url),
            scanner=bool(self.scan_url),
        )


cfg = Settings()
if cfg.chunk_overlap >= cfg.chunk_size:
    raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE")
