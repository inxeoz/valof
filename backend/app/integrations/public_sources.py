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


GOVAPI_DATASET_ID = settings.govapi_dataset_id or "4dbe5667-7b6b-41d7-82af-211562424d9a"
GOVAPI_PAGE_SIZE = 100
GOVAPI_PAGE_CAP = 20
SNAPSHOT_CAVEAT = "Dated government snapshot; not live MCA21 and not offer issuance evidence."


def _snapshot_at(payload: dict) -> datetime | None:
    metadata = payload.get("metadata")
    if isinstance(metadata, list):
        metadata = metadata[0] if metadata else {}
    if not isinstance(metadata, dict):
        metadata = {}
    for key in ("datasetMetadataDate", "dataset_metadata_date", "metadataDate", "metadata_date", "last_update", "lastUpdated"):
        value = metadata.get(key) or payload.get(key)
        if not value:
            continue
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed
        except ValueError:
            continue
    return None


def govapi(cin: str, legal_name: str) -> IntegrationResult:
    now = datetime.now(UTC)
    if not settings.govapi:
        return IntegrationResult("GOVAPI", "UNAVAILABLE", {}, now, limitation="GOVAPI key is not configured. " + SNAPSHOT_CAVEAT)
    filter_name, filter_value = ("CIN", cin.strip().upper()) if cin else ("CompanyName", legal_name)
    if not filter_value:
        return IntegrationResult("GOVAPI", "EMPTY", {"records": [], "record_count": 0}, now, limitation=SNAPSHOT_CAVEAT)
    url = "https://api.data.gov.in/resource/" + GOVAPI_DATASET_ID
    records: list[dict] = []
    snapshot_at = None
    offset = 0
    capped = False
    try:
        for _page in range(GOVAPI_PAGE_CAP):
            response = _get(url, params={
                "api-key": settings.govapi, "format": "json",
                f"filters[{filter_name}]": filter_value, "offset": offset, "limit": GOVAPI_PAGE_SIZE,
            })
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("GOVAPI response is not an object")
            page = payload.get("records") or []
            if not isinstance(page, list):
                raise ValueError("GOVAPI records are not a list")
            records.extend(page)
            snapshot_at = snapshot_at or _snapshot_at(payload)
            offset += len(page)
            total = payload.get("total", payload.get("count"))
            if len(page) < GOVAPI_PAGE_SIZE or (total is not None and str(total).isdigit() and offset >= int(total)):
                break
        else:
            capped = True
    except (ExternalUnavailable, ValueError, TypeError, KeyError):
        return IntegrationResult("GOVAPI", "ERROR", {}, now, limitation="GOVAPI could not be reached. " + SNAPSHOT_CAVEAT)
    matches = [row for row in records if isinstance(row, dict) and str(row.get(filter_name, "")) == filter_value]
    limitation = SNAPSHOT_CAVEAT + (" Partial results: the page cap was reached." if capped else "")
    return IntegrationResult(
        "GOVAPI", "OK" if matches else "EMPTY",
        {"records": matches, "record_count": len(records), "filter": {filter_name: filter_value}, "pages": min(GOVAPI_PAGE_CAP, max(1, (offset + GOVAPI_PAGE_SIZE - 1) // GOVAPI_PAGE_SIZE))},
        now, snapshot_at=snapshot_at, limitation=limitation,
    )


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
