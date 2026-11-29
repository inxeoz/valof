import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_browser_security_defaults_are_valid():
    settings = Settings(
        _env_file=None,
        cors_origins="http://localhost:5173",
        cookie_secure=False,
        cookie_samesite="lax",
    )
    assert settings.cors_origin_list == ["http://localhost:5173"]
    assert settings.cookie_samesite == "lax"
    assert settings.cookie_secure is False


def test_wildcard_cors_origin_is_rejected():
    with pytest.raises(ValidationError, match="CORS_ORIGINS"):
        Settings(_env_file=None, cors_origins="*")


def test_samesite_none_requires_secure_cookie():
    with pytest.raises(ValidationError, match="COOKIE_SAMESITE"):
        Settings(_env_file=None, cookie_samesite="none")
    settings = Settings(_env_file=None, cookie_samesite="none", cookie_secure=True)
    assert settings.cookie_secure is True
