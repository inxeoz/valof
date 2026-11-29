import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

import jwt

from .config import settings


def utcnow() -> datetime:
    return datetime.now(UTC)


def iso(value: datetime | None = None) -> str:
    return (value or utcnow()).isoformat().replace("+00:00", "Z")


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def create_session_token(user) -> tuple[str, str, datetime]:
    now = utcnow()
    jti = secrets.token_urlsafe(24)
    expires = now + timedelta(minutes=settings.session_ttl_minutes)
    token = jwt.encode(
        {
            "sub": str(user.id),
            "role": user.role,
            "company_id": user.company_id,
            "jti": jti,
            "iat": now,
            "exp": expires,
            "iss": "offertrust",
            "aud": "offertrust-api",
        },
        settings.signing_secret,
        algorithm="HS256",
    )
    csrf = create_csrf_token(jti)
    return token, csrf, expires


def decode_session_token(token: str) -> dict:
    return jwt.decode(
        token,
        settings.signing_secret,
        algorithms=["HS256"],
        issuer="offertrust",
        audience="offertrust-api",
        options={"require": ["sub", "role", "jti", "iat", "exp", "iss", "aud"]},
    )


def create_csrf_token(jti: str) -> str:
    now = utcnow()
    payload = f"{jti}.{int(now.timestamp())}.{secrets.token_urlsafe(16)}"
    signature = hmac.new(settings.signing_secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return jwt.encode({"jti": jti, "iat": now, "exp": now + timedelta(minutes=settings.csrf_ttl_minutes)}, settings.signing_secret, algorithm="HS256") + "." + signature


def csrf_valid(header: str | None, cookie: str | None, session_jti: str) -> bool:
    if not header or not cookie or not hmac.compare_digest(header, cookie):
        return False
    token = cookie.rsplit(".", 1)[0]
    try:
        claims = jwt.decode(token, settings.signing_secret, algorithms=["HS256"], options={"require": ["jti", "exp"]})
    except jwt.PyJWTError:
        return False
    return claims.get("jti") == session_jti
