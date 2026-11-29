''
from datetime import UTC, datetime

import httpx

from app.core.config import settings

from .base import ExternalUnavailable, IntegrationResult


def _get(url: str, *, params=None, headers=None) -> httpx.Response:
    try:
        response = httpx.get(url, params=params, headers=headers, timeout=httpx.Timeout(settings.http_read_timeout_seconds, connect=settings.http_connect_timeout_seconds), follow_redirects=True)
        response.raise_for_status()
        if len(response.content) > 2_000_000:
            raise ExternalUnavailable("PUBLIC_SOURCE", "Response exceeded size limit")
        return response
    except httpx.HTTPError as error:
        raise ExternalUnavailable("PUBLIC_SOURCE") from error


def govapi(cin: str, legal_name: str) -> IntegrationResult:
    now = datetime.now(UTC)
    if not settings.govapi or not settings.govapi_dataset_id:
        return IntegrationResult("GOVAPI", "UNAVAILABLE", {}, now, limitation="GOVAPI key or dataset ID is not configured.")
    try:
        response = _get("https://api.data.gov.in/resource/" + settings.govapi_dataset_id, params={"api-key": settings.govapi, "limit": 100})
        records = response.json().get("records", [])
        key = next((key for key in records[0] if key.lower().replace(" ", "_") in {"cin", "corporate_identification_number"} if records), None)
        normalized = cin.upper().replace(" ", "")
        matches = [row for row in records if key and str(row.get(key, "")).upper().replace(" ", "") == normalized]
        return IntegrationResult("GOVAPI", "OK" if matches else "EMPTY", {"records": matches, "record_count": len(records)}, now, limitation="Dated government snapshot; not live MCA21 and not offer issuance evidence.")
    except Exception:
        return IntegrationResult("GOVAPI", "ERROR", {}, now, limitation="GOVAPI could not be reached.")


def dns(domain: str) -> IntegrationResult:
    now = datetime.now(UTC)
    try:
        response = _get("https://cloudflare-dns.com/dns-query", params={"name": domain, "type": "A"}, headers={"accept": "application/dns-json"})
        payload = response.json()
        return IntegrationResult("DNS", "OK" if payload.get("Status") == 0 else "EMPTY", payload, now, limitation="DNS presence is supporting evidence only.")
    except ExternalUnavailable:
        return IntegrationResult("DNS", "UNAVAILABLE", {}, now, limitation="DNS-over-HTTPS could not be reached.")


def rdap(domain: str) -> IntegrationResult:
    now = datetime.now(UTC)
    try:
        response = _get(f"https://rdap.org/domain/{domain}")
        payload = response.json()
        return IntegrationResult("RDAP", "OK" if payload.get("ldhName") else "EMPTY", payload, now, limitation="RDAP registration data is not offer issuance evidence.")
    except ExternalUnavailable:
        return IntegrationResult("RDAP", "UNAVAILABLE", {}, now, limitation="RDAP could not be reached.")


def certificate_history(domain: str) -> IntegrationResult:
    now = datetime.now(UTC)
    try:
        response = _get("https://crt.sh/", params={"q": f"%.{domain}", "output": "json"})
        payload = response.json()
        return IntegrationResult("CRT_SH", "OK" if payload else "EMPTY", {"entries": payload[:100]}, now, limitation="Certificate history is supporting evidence only.")
    except ExternalUnavailable:
        return IntegrationResult("CRT_SH", "UNAVAILABLE", {}, now, limitation="crt.sh could not be reached.")
