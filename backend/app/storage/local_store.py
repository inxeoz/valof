import hashlib
import json
import os
import secrets
from datetime import UTC, datetime
from pathlib import Path

from app.core.config import settings

MIME_EXTENSIONS = {"application/pdf": ".pdf", "image/png": ".png", "image/jpeg": ".jpg"}


class LocalStore:
    def __init__(self, base_dir: str, evidence: bool = False):
        self.base_dir = Path(base_dir)
        self.evidence = evidence

    def _key(self, suffix: str) -> str:
        now = datetime.now(UTC)
        relative = Path(str(now.year), f"{now.month:02d}", f"{secrets.token_hex(16)}{suffix}")
        target = self.base_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        target.parent.chmod(0o700)
        return str(relative)

    def write_bytes(self, content: bytes, suffix: str) -> tuple[str, str]:
        key = self._key(suffix)
        target = self.base_dir / key
        temporary = target.with_suffix(target.suffix + ".tmp")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, target)
            target.chmod(0o600)
        finally:
            temporary.unlink(missing_ok=True)
        return key, hashlib.sha256(content).hexdigest()

    def write_json(self, payload: dict) -> tuple[str, str]:
        content = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
        return self.write_bytes(content, ".json")

    def read_bytes(self, key: str) -> bytes:
        target = (self.base_dir / key).resolve()
        if not target.is_relative_to(self.base_dir.resolve()):
            raise ValueError("Invalid storage key")
        return target.read_bytes()


document_store = LocalStore(settings.document_store_dir)
evidence_store = LocalStore(settings.evidence_store_dir, evidence=True)
