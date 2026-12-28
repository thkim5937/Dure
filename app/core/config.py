from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_ENV: str = "local"
    DATABASE_URL: str | None = None  # unused for now
    LLM_API_KEY: SecretStr | None = None  # read via .get_secret_value() at point of use
    LLM_DAILY_CALL_LIMIT: int = 20  # TRD 8.1: demo daily AI limit is 20
    SUPABASE_URL: str | None = None
    SUPABASE_SERVICE_ROLE_KEY: SecretStr | None = None
    SUPABASE_PUBLISHABLE_KEY: str | None = None  # public "sb_publishable_..." key, served to /admin
    LLM_WORKSPACE_ID: str | None = None  # optional; sent only when the key is not workspace-scoped
    AI_MODEL: str = "claude-haiku-5-5"
    REPO_BACKEND: Literal["memory", "supabase"] = "memory"
    AI_BACKEND: Literal["fake", "anthropic"] = "fake"
    SUPABASE_JWT_AUDIENCE: str = "authenticated"
    MEMORY_DEMO_OWNERS: str | None = None  # "business_id:user_uuid,..." (non-secret)

    @model_validator(mode="after")
    def _require_backend_keys(self) -> "Settings":
        missing = []
        if self.REPO_BACKEND == "supabase":
            if not self.SUPABASE_URL:
                missing.append("SUPABASE_URL")
            if self.SUPABASE_SERVICE_ROLE_KEY is None:
                missing.append("SUPABASE_SERVICE_ROLE_KEY")
        if self.AI_BACKEND == "anthropic" and self.LLM_API_KEY is None:
            missing.append("LLM_API_KEY")
        if missing:
            raise ValueError("missing required setting(s) for selected backend: " + ", ".join(missing))
        return self

    def ensure_backends_implemented(self) -> None:
        """Fail fast at startup for backends that are selected but not built yet."""
        if self.AI_BACKEND not in ("fake", "anthropic"):
            raise RuntimeError(f"AI_BACKEND={self.AI_BACKEND} is not implemented yet; use fake.")

    @property
    def supabase_issuer(self) -> str | None:
        if not self.SUPABASE_URL:
            return None
        return self.SUPABASE_URL.rstrip("/") + "/auth/v1"

    @property
    def supabase_jwks_url(self) -> str | None:
        issuer = self.supabase_issuer
        return None if issuer is None else issuer + "/.well-known/jwks.json"


settings = Settings()
