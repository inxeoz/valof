
import httpx

from app.core.config import settings
from app.core.errors import DomainError


class SupabaseUnavailable(DomainError):
    pass


class SupabaseAuth:
    def __init__(self):
        self.base = settings.supabase_url.rstrip("/")
        self.timeout = httpx.Timeout(settings.http_read_timeout_seconds, connect=settings.http_connect_timeout_seconds)

    def _headers(self, admin: bool = False) -> dict:
        key = settings.supabase_secret_key if admin else settings.supabase_publishable_key
        return {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    def _request(self, method: str, path: str, *, admin=False, json=None, params=None):
        if not self.base or not (settings.supabase_secret_key if admin else settings.supabase_publishable_key):
            raise SupabaseUnavailable(502, "EXTERNAL_UNAVAILABLE", "Supabase Auth is not configured.")
        try:
            response = httpx.request(method, self.base + path, headers=self._headers(admin), json=json, params=params, timeout=self.timeout)
        except httpx.HTTPError as error:
            raise SupabaseUnavailable(502, "EXTERNAL_UNAVAILABLE", "Supabase Auth is unavailable.") from error
        if response.status_code >= 500:
            raise SupabaseUnavailable(502, "EXTERNAL_UNAVAILABLE", "Supabase Auth is unavailable.")
        if response.status_code >= 400:
            raise DomainError(502, "EXTERNAL_UNAVAILABLE", "Supabase Auth rejected the request.", {"status": response.status_code})
        return response

    def login(self, email: str, password: str) -> dict:
        response = self._request("POST", "/auth/v1/token?grant_type=password", json={"email": email, "password": password})
        return response.json()

    def register(self, email: str, password: str, full_name: str, phone: str | None) -> dict:
        metadata = {"full_name": full_name}
        if phone:
            metadata["phone"] = phone
        response = self._request("POST", "/auth/v1/signup", json={"email": email, "password": password, "data": metadata})
        return response.json()

    def create_confirmed_user(self, email: str, password: str, full_name: str) -> dict:
        response = self._request("POST", "/auth/v1/admin/users", admin=True, json={"email": email, "password": password, "email_confirm": True, "user_metadata": {"full_name": full_name}})
        return response.json()

    def find_user_by_email(self, email: str) -> dict | None:
        response = self._request("GET", "/auth/v1/admin/users", admin=True, params={"filter": f"email.eq.{email}"})
        users = response.json().get("users", [])
        return users[0] if users else None

    def confirm_user(self, user_id: str):
        self._request("PUT", f"/auth/v1/admin/users/{user_id}", admin=True, json={"email_confirm": True})

    def delete_user(self, user_id: str):
        self._request("DELETE", f"/auth/v1/admin/users/{user_id}", admin=True)

    def sign_out(self, refresh_token: str):
        self._request("POST", "/auth/v1/logout", json={"refresh_token": refresh_token})


supabase_auth = SupabaseAuth()
