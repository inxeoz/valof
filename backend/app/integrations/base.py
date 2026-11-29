from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass
class IntegrationResult:
    source: str
    status: str
    payload: dict[str, Any]
    retrieved_at: datetime
    snapshot_at: datetime | None = None
    limitation: str = ""
    raw_ref: str | None = None


class ExternalUnavailable(Exception):
    def __init__(self, source: str, message: str = "External source unavailable"):
        self.source = source
        super().__init__(message)
