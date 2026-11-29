from pathlib import Path
from typing import Literal, Self
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]
BACKEND_DIR = Path(__file__).resolve().parents[2]


def normalize_database_url(value: str | None) -> str | None:
    if not value:
        return None
    parts = urlsplit(value)
    query = [(key, item) for key, item in parse_qsl(parts.query) if key != "pgbouncer"]
    normalized = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
    if parts.scheme == "sqlite" and not parts.netloc and normalized.startswith("sqlite:/") and not normalized.startswith("sqlite://"):
        normalized = "sqlite://" + normalized[len("sqlite:"):]
    if normalized.startswith("postgresql://"):
        normalized = normalized.replace("postgresql://", "postgresql+psycopg://", 1)
    return normalized


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR / ".env", BACKEND_DIR / ".env.local"),
        extra="ignore",
        case_sensitive=False,
    )

    @model_validator(mode="after")
    def validate_browser_security_settings(self) -> Self:
        if "*" in self.cors_origin_list:
            raise ValueError("CORS_ORIGINS cannot be '*' when credentialed requests are enabled.")
        if self.cookie_samesite == "none" and not self.cookie_secure:
            raise ValueError("COOKIE_SAMESITE='none' requires COOKIE_SECURE=true.")
        return self

    supabase_url: str = ""
    supabase_publishable_key: str = ""
    supabase_secret_key: str = ""
    supabase_jwks_url: str = ""
    supabase_storage_bucket: str | None = None
    database_url: str | None = None
    direct_url: str | None = None
    app_jwt_secret: str | None = None
    jwt_secret: str | None = None
    govapi: str = ""
    adapi: str = ""
    opencodeapi: str = ""
    govapi_dataset_id: str = ""
    seed_password: str | None = None
    offertrust_candidate_email: str = "asha@example.com"
    offertrust_candidate_password: str | None = None
    offertrust_enrolled_hr_email: str = "priya@acmetech.example"
    offertrust_enrolled_hr_password: str | None = None
    offertrust_non_enrolled_hr_email: str = "meera@northstar.example"
    offertrust_non_enrolled_hr_password: str | None = None
    offertrust_reviewer_email: str = "reviewer@example.com"
    offertrust_reviewer_password: str | None = None
    offertrust_platform_admin_email: str = "admin@example.com"
    offertrust_platform_admin_password: str | None = None
    document_store_dir: str = str(ROOT_DIR / "data" / "documents")
    evidence_store_dir: str = str(ROOT_DIR / "data" / "evidence")
    session_ttl_minutes: int = 60
    csrf_ttl_minutes: int = 60
    verification_request_ttl_hours: int = 72
    verification_request_ttl_seconds: int | None = None
    compensation_grant_ttl_days: int = 2
    document_analysis_consent_ttl_minutes: int = 60
    upload_max_bytes: int = 10 * 1024 * 1024
    upload_pdf_max_pages: int = 100
    http_connect_timeout_seconds: float = 3.0
    http_read_timeout_seconds: float = 8.0
    opencode_primary_model: str = "beam-free"
    opencode_fallback_model: str = "gpt-5-nano"
    rate_limit_per_minute: int = 120
    log_level: str = "INFO"
    docs_enabled: bool = False
    cors_origins: str = "http://localhost:5173"
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    adapi_base_url: str = ""
    rdap_bootstrap_url: str = "https://data.iana.org/rdap/dns.json"

    @property
    def signing_secret(self) -> str:
        secret = self.app_jwt_secret or self.jwt_secret
        if not secret:
            raise RuntimeError("APP_JWT_SECRET is required (JWT_SECRET is accepted as a fallback)")
        return secret

    @property
    def runtime_database_url(self) -> str:
        return normalize_database_url(self.database_url) or "sqlite:///" + str(ROOT_DIR / "data" / "offertrust.sqlite3")

    @property
    def migration_database_url(self) -> str:
        return normalize_database_url(self.direct_url) or self.runtime_database_url

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


settings = Settings()
