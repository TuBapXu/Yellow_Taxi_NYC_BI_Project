"""Application configuration loaded from environment variables."""
from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Settings:
    app_title: str = "NYC Yellow Taxi BI Hub"
    app_version: str = "1.0.0"

    # PostgreSQL DW connection (read-only queries enforced at DB session level)
    pg_host: str = os.getenv("POSTGRES_HOST", "postgres")
    pg_port: int = int(os.getenv("POSTGRES_PORT", "5432"))
    pg_db: str = os.getenv("POSTGRES_DB", "DW_DB")
    pg_user: str = os.getenv("POSTGRES_USER", "postgres")
    pg_password: str = os.getenv("POSTGRES_PASSWORD", "admin123")

    # Query safety limits
    sql_timeout_ms: int = int(os.getenv("SQL_TIMEOUT_MS", "15000"))
    sql_max_rows: int = int(os.getenv("SQL_MAX_ROWS", "200"))

    # Optional LLM provider ("auto" | "gemini" | "openai" | "offline")
    llm_provider: str = os.getenv("LLM_PROVIDER", "auto").strip().lower()
    llm_api_key: str = (
        os.getenv("LLM_API_KEY")
        or os.getenv("GEMINI_API_KEY")
        or os.getenv("OPENAI_API_KEY")
        or ""
    ).strip()
    llm_model: str = os.getenv("LLM_MODEL", "").strip()
    llm_base_url: str = os.getenv("LLM_BASE_URL", "").strip()
    llm_timeout_seconds: float = float(os.getenv("LLM_TIMEOUT_SECONDS", "12.0"))

    @property
    def llm_enabled(self) -> bool:
        return self.llm_provider != "offline" and bool(self.llm_api_key)

    @property
    def resolved_provider(self) -> str:
        if not self.llm_enabled:
            return "offline"
        if self.llm_provider in ("gemini", "openai"):
            return self.llm_provider
        if os.getenv("GEMINI_API_KEY") and not os.getenv("OPENAI_API_KEY"):
            return "gemini"
        if self.llm_api_key.startswith("AIza") or self.llm_model.lower().startswith("gemini"):
            return "gemini"
        return "openai"

    @property
    def resolved_model(self) -> str:
        if self.llm_model:
            return self.llm_model
        if self.resolved_provider == "gemini":
            return "gemini-2.0-flash"
        return "gpt-4o-mini"


settings = Settings()
