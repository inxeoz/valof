import json
from datetime import UTC, datetime

import httpx

from app.core.config import settings

from .base import IntegrationResult


def map_extracted_text(text: str, fields: list[str]) -> IntegrationResult:
    now = datetime.now(UTC)
    if not settings.opencodeapi:
        return IntegrationResult("OPENCODE", "UNAVAILABLE", {}, now, limitation="OpenCode API key is not configured.")
    prompt = "Return only strict JSON with these keys, using null when absent: " + json.dumps(fields) + ". Do not infer missing facts.\n\n" + text[:30000]
    last_error = None
    for model in (settings.opencode_primary_model, settings.opencode_fallback_model):
        try:
            response = httpx.post(
                "https://opencode.ai/zen/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.opencodeapi}", "Content-Type": "application/json"},
                json={"model": model, "messages": [{"role": "user", "content": prompt}], "response_format": {"type": "json_object"}, "temperature": 0},
                timeout=httpx.Timeout(settings.http_read_timeout_seconds, connect=settings.http_connect_timeout_seconds),
            )
            if response.status_code in {403, 429}:
                last_error = response.status_code
                continue
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            return IntegrationResult("OPENCODE", "OK", {"fields": parsed}, now, limitation="Model extraction is Evidence only; it never decides verification.")
        except (httpx.HTTPError, ValueError, KeyError) as error:
            last_error = error
    return IntegrationResult("OPENCODE", "UNAVAILABLE", {}, now, limitation=f"OpenCode extraction was unavailable after fallback ({type(last_error).__name__}).")
