import json
from datetime import UTC, datetime

import httpx
from pydantic import ValidationError

from app.core.config import settings
from app.schemas import StructuredOfferRequest
from app.storage.local_store import evidence_store

from .base import IntegrationResult

MAPPING_PROMPT_VERSION = "strict-json-v1"
MAPPING_SCHEMA_VERSION = "structured-offer-v1"
MAPPING_CAVEAT = "Model extraction is Evidence only; it never decides verification."


def _strict_fields(parsed, fields: list[str]) -> dict:
    if not isinstance(parsed, dict) or set(parsed) - set(fields):
        raise ValueError("Strict JSON mapping rejected extra or non-object fields")
    return StructuredOfferRequest.model_validate(parsed).model_dump(mode="json")


def _raw_reference(model: str, content: str) -> str | None:
    if not content:
        return None
    raw = {"source": "OPENCODE", "model": model, "prompt_version": MAPPING_PROMPT_VERSION, "raw_response": content}
    return evidence_store.write_json(raw)[1]


def map_extracted_text(text: str, fields: list[str]) -> IntegrationResult:
    now = datetime.now(UTC)
    if not settings.opencodeapi:
        return IntegrationResult("OPENCODE", "UNAVAILABLE", {}, now, limitation="OpenCode API key is not configured. " + MAPPING_CAVEAT)
    prompt = (
        "Return only strict JSON with these keys, using null when absent: " + json.dumps(fields)
        + ". Do not add other keys and do not infer missing facts.\n\n" + text[:30000]
    )
    statuses = []
    for model in (settings.opencode_primary_model, settings.opencode_fallback_model):
        try:
            response = httpx.post(
                "https://opencode.ai/zen/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.opencodeapi}", "Content-Type": "application/json"},
                json={"model": model, "messages": [{"role": "user", "content": prompt}], "response_format": {"type": "json_object"}, "temperature": 0},
                timeout=httpx.Timeout(settings.http_read_timeout_seconds, connect=settings.http_connect_timeout_seconds),
            )
        except httpx.HTTPError:
            return IntegrationResult("OPENCODE", "UNAVAILABLE", {}, now, limitation="OpenCode could not be reached. " + MAPPING_CAVEAT)
        if response.status_code in {403, 429}:
            statuses.append(str(response.status_code))
            continue
        try:
            response.raise_for_status()
            if len(response.content) > 2_000_000:
                raise ValueError("Model response exceeded size limit")
            content = response.json()["choices"][0]["message"]["content"]
            parsed = json.loads(content) if isinstance(content, str) else content
            validated = _strict_fields(parsed, fields)
        except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError, ValidationError):
            return IntegrationResult("OPENCODE", "UNAVAILABLE", {}, now, raw_ref=_raw_reference(model, response.text), limitation="Strict JSON mapping failed; no fallback was used. " + MAPPING_CAVEAT)
        return IntegrationResult(
            "OPENCODE", "OK",
            {"fields": validated, "model_name": model, "prompt_version": MAPPING_PROMPT_VERSION, "schema_version": MAPPING_SCHEMA_VERSION},
            now, raw_ref=_raw_reference(model, response.text), limitation=MAPPING_CAVEAT,
        )
    return IntegrationResult("OPENCODE", "UNAVAILABLE", {}, now, limitation="OpenCode fallback exhausted after HTTP " + ", ".join(statuses) + ". " + MAPPING_CAVEAT)
