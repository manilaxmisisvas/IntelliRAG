from backend.config import Settings


def test_vercel_origin_allowlist(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setenv("VERCEL_PROJECT_PRODUCTION_URL", "demo.example.org")
    monkeypatch.setenv("VERCEL_URL", "demo-build.vercel.app")
    monkeypatch.delenv("VERCEL_BRANCH_URL", raising=False)
    settings = Settings(_env_file=None, frontend_origin="")
    assert settings.allowed_origins == [
        "https://demo-build.vercel.app",
        "https://demo.example.org",
    ]
    monkeypatch.setenv("VERCEL_ENV", "preview")
    assert settings.allowed_origins == ["https://demo-build.vercel.app"]


def test_custom_domain_and_local_defaults(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    prod = Settings(
        _env_file=None, app_env="production", frontend_origin="https://app.example.org/"
    )
    assert prod.allowed_origins == ["https://app.example.org"]
    dev = Settings(_env_file=None, app_env="development", frontend_origin="")
    assert dev.allowed_origins == ["http://localhost:5173"]
