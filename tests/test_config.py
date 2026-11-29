import pytest
from pydantic import ValidationError

from app.core.config import Settings


def make(**kw) -> Settings:
    return Settings(_env_file=None, **kw)


def test_urls_without_trailing_slash():
    s = make(SUPABASE_URL="https://example.test")
    assert s.supabase_issuer == "https://example.test/auth/v1"
    assert s.supabase_jwks_url == "https://example.test/auth/v1/.well-known/jwks.json"


def test_urls_with_trailing_slash():
    s = make(SUPABASE_URL="https://example.test/")
    assert s.supabase_issuer == "https://example.test/auth/v1"
    assert s.supabase_jwks_url == "https://example.test/auth/v1/.well-known/jwks.json"


def test_urls_none_when_unset(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    s = make()
    assert s.SUPABASE_URL is None
    assert s.supabase_issuer is None
    assert s.supabase_jwks_url is None


def test_audience_default(monkeypatch):
    monkeypatch.delenv("SUPABASE_JWT_AUDIENCE", raising=False)
    assert make().SUPABASE_JWT_AUDIENCE == "authenticated"


def test_secrets_not_in_repr_or_str():
    s = make(SUPABASE_SERVICE_ROLE_KEY="sentinel-service-key", LLM_API_KEY="sentinel-llm-key")
    for text in (repr(s), str(s)):
        assert "sentinel-service-key" not in text
        assert "sentinel-llm-key" not in text


def test_backend_defaults(monkeypatch):
    for k in ("REPO_BACKEND", "AI_BACKEND", "AI_MODEL", "LLM_DAILY_CALL_LIMIT"):
        monkeypatch.delenv(k, raising=False)
    s = make()
    assert s.REPO_BACKEND == "memory"
    assert s.AI_BACKEND == "fake"
    assert s.AI_MODEL == "claude-haiku-5-5"
    assert s.LLM_DAILY_CALL_LIMIT == 20  # TRD 8.1: demo daily AI limit is 20


def test_supabase_backend_requires_url_and_service_key(monkeypatch):
    for k in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(ValidationError, match="SUPABASE_SERVICE_ROLE_KEY"):
        make(REPO_BACKEND="supabase", SUPABASE_URL="https://example.test")
    with pytest.raises(ValidationError, match="SUPABASE_URL"):
        make(REPO_BACKEND="supabase", SUPABASE_SERVICE_ROLE_KEY="k")
    s = make(REPO_BACKEND="supabase", SUPABASE_URL="https://example.test", SUPABASE_SERVICE_ROLE_KEY="k")
    assert s.SUPABASE_SERVICE_ROLE_KEY.get_secret_value() == "k"


def test_anthropic_backend_requires_llm_key(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    with pytest.raises(ValidationError, match="LLM_API_KEY"):
        make(AI_BACKEND="anthropic")
    assert make(AI_BACKEND="anthropic", LLM_API_KEY="k").AI_BACKEND == "anthropic"
