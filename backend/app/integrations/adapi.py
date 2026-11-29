from datetime import UTC, datetime

import httpx

from app.core.config import settings

from .base import ExternalUnavailable, IntegrationResult


def extract_document(content: bytes, mime_type: str, filename: str) -> IntegrationResult:
    now = datetime.now(UTC)
    if not settings.adapi or not settings.adapi_base_url:
        raise ExternalUnavailable("ADAPI", "ADAPI is not configured")
    try:
        response = httpx.post(
            settings.adapi_base_url.rstrip("/") + "/extract",
            headers={"Authorization": f"Bearer {settings.adapi}"},
            files={"file": (filename, content, mime_type)},
            timeout=httpx.Timeout(settings.http_read_timeout_seconds, connect=settings.http_connect_timeout_seconds),
        )
        response.raise_for_status()
        return IntegrationResult("ADAPI", "OK", response.json(), now, limitation="ADAPI extraction is Evidence only.")
    except httpx.HTTPError as error:
        raise ExternalUnavailable("ADAPI") from error
