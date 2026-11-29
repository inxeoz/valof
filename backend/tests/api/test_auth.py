from app.core.errors import DomainError
from app.core.security import create_csrf_token, csrf_valid
from app.integrations.supabase_auth import supabase_auth


def test_fresh_csrf_token_validates():
    token = create_csrf_token("public")
    assert token.count(".") == 3
    assert csrf_valid(token, token, "public")
    assert not csrf_valid("invalid-token", token, "public")


def test_profile_routes_and_aliases(client, candidate):
    from app.core.security import create_session_token
    token, csrf, _expires = create_session_token(candidate)
    client.cookies.set("ot_session", token)
    client.cookies.set("ot_csrf", csrf)
    headers = {"X-CSRF-Token": csrf}
    for path in ("/api/v1/auth/me/profile", "/api/v1/me/profile"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.json()["user_id"] == candidate.id
    for path in ("/api/v1/auth/me/profile", "/api/v1/me/profile"):
        response = client.patch(path, headers=headers, json={"location": "Indore"})
        assert response.status_code == 200
        assert response.json()["location"] == "Indore"


def test_csrf_response_exposes_token_for_cross_origin_clients(client):
    from app.core.config import settings

    origin = settings.cors_origin_list[0]
    response = client.get("/api/v1/auth/csrf", headers={"Origin": origin})
    assert response.status_code == 200
    assert response.headers["X-CSRF-Token"] == response.json()["csrf_token"]
    assert "X-CSRF-Token" in response.headers["access-control-expose-headers"]


def test_login_returns_rotated_csrf_token_header(client, candidate, monkeypatch):
    tokens = {
        "user": {"id": candidate.supabase_auth_user_id, "email": candidate.email},
        "refresh_token": "test-refresh-token",
    }
    monkeypatch.setattr(supabase_auth, "login", lambda *_args: tokens)
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    response = client.post(
        "/api/v1/auth/login",
        json={"email": candidate.email, "password": "StrongPass123"},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200
    assert response.headers["X-CSRF-Token"]
    assert response.headers["X-CSRF-Token"] != csrf
    cookie = next(value for value in response.headers.get_list("set-cookie") if value.startswith("ot_csrf="))
    assert cookie.startswith(f"ot_csrf={response.headers['X-CSRF-Token']};")


def test_login_with_fresh_csrf_reaches_credentials(client, monkeypatch):
    def reject(_email, _password):
        raise DomainError(401, "AUTH_INVALID_CREDENTIALS", "bad credentials")

    monkeypatch.setattr(supabase_auth, "login", reject)
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "missing@example.invalid", "password": "incorrect-password"},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_INVALID_CREDENTIALS"
