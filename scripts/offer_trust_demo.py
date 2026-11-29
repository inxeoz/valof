#!/usr/bin/env python3
"""Exercise both OfferTrust demo paths through the public HTTP API.

The runner intentionally uses only the Python standard library. Credentials are
read from the process environment or an opt-in dotenv file and are never logged.
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any


class DemoFailure(RuntimeError):
    """A failed integration assertion with a secret-free message."""


@dataclass(frozen=True)
class Account:
    email: str
    password: str


@dataclass(frozen=True)
class Config:
    base_url: str
    candidate: Account
    enrolled_hr: Account
    non_enrolled_hr: Account
    platform_admin: Account


@dataclass(frozen=True)
class Options:
    env_file: Path
    http_timeout: float
    poll_seconds: float
    offer_wait_seconds: float
    timeout_wait_seconds: float
    timeout_mode: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--env-file",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "backend" / ".env.local",
        help="dotenv file to read; process environment values take precedence",
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get("OFFERTRUST_BASE_URL", "http://127.0.0.1:8000"),
        help="backend origin without an /api/v1 suffix",
    )
    parser.add_argument(
        "--http-timeout",
        type=float,
        default=float(os.environ.get("OFFERTRUST_HTTP_TIMEOUT_SECONDS", "30")),
    )
    parser.add_argument(
        "--poll-seconds",
        type=float,
        default=float(os.environ.get("OFFERTRUST_POLL_SECONDS", "5")),
    )
    parser.add_argument(
        "--offer-wait-seconds",
        type=float,
        default=float(os.environ.get("OFFERTRUST_OFFER_WAIT_SECONDS", "240")),
    )
    parser.add_argument(
        "--timeout-wait-seconds",
        type=float,
        default=float(os.environ.get("OFFERTRUST_TIMEOUT_WAIT_SECONDS", "1800")),
        help="maximum total wait for an unanswered request to expire and be processed",
    )
    timeout_group = parser.add_mutually_exclusive_group()
    timeout_group.add_argument(
        "--skip-timeout",
        dest="timeout_mode",
        action="store_const",
        const="skip",
        help="run the response path but omit the real-time timeout fixture",
    )
    timeout_group.add_argument(
        "--require-timeout",
        dest="timeout_mode",
        action="store_const",
        const="require",
        help="require the real-time timeout fixture (the default)",
    )
    parser.set_defaults(timeout_mode=os.environ.get("OFFERTRUST_TIMEOUT_MODE", "require"))
    args = parser.parse_args()
    if args.timeout_mode not in {"require", "skip"}:
        parser.error("OFFERTRUST_TIMEOUT_MODE must be 'require' or 'skip'")
    for name in ("http_timeout", "poll_seconds", "offer_wait_seconds", "timeout_wait_seconds"):
        value = getattr(args, name)
        if value <= 0:
            parser.error(f"--{name.replace('_', '-')} must be greater than zero")
    if args.poll_seconds < 1:
        parser.error("--poll-seconds must be at least one second")
    return args


def read_dotenv(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    values: dict[str, str] = {}
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            raise DemoFailure(f"Invalid dotenv syntax at line {line_number}; expected KEY=VALUE")
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key or any(character.isspace() for character in key):
            raise DemoFailure(f"Invalid dotenv key at line {line_number}")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key] = value
    return values


def load_config(args: argparse.Namespace) -> Config:
    file_values = read_dotenv(args.env_file)
    values = {**file_values, **os.environ}

    def setting(name: str, default: str = "") -> str:
        return values.get(name, default).strip()

    def account(prefix: str, default_email: str) -> Account:
        email = setting(f"OFFERTRUST_{prefix}_EMAIL", default_email)
        if not email:
            raise DemoFailure(f"OFFERTRUST_{prefix}_EMAIL must not be empty")
        password = setting(f"OFFERTRUST_{prefix}_PASSWORD") or setting("SEED_PASSWORD")
        if not password:
            raise DemoFailure(
                f"Set OFFERTRUST_{prefix}_PASSWORD or SEED_PASSWORD before running the demo"
            )
        return Account(email=email, password=password)

    parsed = urllib.parse.urlsplit(args.base_url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or parsed.path not in {"", "/"}
    ):
        raise DemoFailure("Base URL must be an HTTP(S) origin without credentials, path, query, or fragment")

    return Config(
        base_url=args.base_url.rstrip("/"),
        candidate=account("CANDIDATE", "asha@example.com"),
        enrolled_hr=account("ENROLLED_HR", "priya@acmetech.example"),
        non_enrolled_hr=account("NON_ENROLLED_HR", "meera@northstar.example"),
        platform_admin=account("PLATFORM_ADMIN", "admin@example.com"),
    )


class ApiClient:
    def __init__(self, base_url: str, http_timeout: float) -> None:
        self.base_url = base_url
        self.http_timeout = http_timeout
        self.csrf_token: str | None = None
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cookies)
        )
        self.last_headers: Any = None
        self.last_error_code: str | None = None

    def request(
        self,
        method: str,
        path: str,
        expected: int | tuple[int, ...],
        body: dict[str, Any] | None = None,
        *,
        csrf: bool = True,
    ) -> Any:
        expected_codes = {expected} if isinstance(expected, int) else set(expected)
        self.last_error_code = None
        data = None
        headers = {"Accept": "application/json"}
        if body is not None:
            data = json.dumps(body, separators=(",", ":")).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if method.upper() in {"POST", "PUT", "PATCH", "DELETE"} and csrf:
            if not self.csrf_token:
                raise DemoFailure("CSRF token is unavailable for an authenticated mutation")
            headers["X-CSRF-Token"] = self.csrf_token
        request = urllib.request.Request(
            self.base_url + path,
            data=data,
            headers=headers,
            method=method.upper(),
        )
        try:
            with self.opener.open(request, timeout=self.http_timeout) as response:
                self.last_headers = response.headers
                status = response.status
                payload = response.read()
        except urllib.error.HTTPError as error:
            self.last_headers = error.headers
            status = error.code
            payload = error.read()
            error.close()
        except (urllib.error.URLError, TimeoutError, OSError):
            raise DemoFailure(f"{method.upper()} {path} could not reach the configured backend") from None

        if status >= 400:
            self.last_error_code = "HTTP_ERROR"
            try:
                error_body = json.loads(payload.decode("utf-8"))
                candidate_code = error_body.get("error", {}).get("code")
                if isinstance(candidate_code, str):
                    self.last_error_code = candidate_code
            except (UnicodeDecodeError, json.JSONDecodeError, AttributeError):
                pass
        if status not in expected_codes:
            code = self.last_error_code or "HTTP_ERROR"
            wanted = ", ".join(str(item) for item in sorted(expected_codes))
            raise DemoFailure(
                f"{method.upper()} {path} returned HTTP {status} {code}; expected {wanted}"
            )
        if status == 204:
            return None
        try:
            return json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise DemoFailure(f"{method.upper()} {path} returned a non-JSON success response") from None

    def csrf(self) -> str:
        response = self.request("GET", "/api/v1/auth/csrf", 200, csrf=False)
        token = response.get("csrf_token")
        if not isinstance(token, str) or not token:
            raise DemoFailure("CSRF endpoint did not return a non-empty csrf_token")
        self.csrf_token = token
        return token

    def login(self, account: Account) -> dict[str, Any]:
        self.csrf()
        response = self.request(
            "POST",
            "/api/v1/auth/login",
            200,
            {"email": account.email, "password": account.password},
        )
        rotated = response.get("csrf_token")
        csrf_cookie = next(
            (cookie.value for cookie in self.cookies if cookie.name == "ot_csrf"),
            None,
        )
        if isinstance(csrf_cookie, str) and csrf_cookie:
            self.csrf_token = csrf_cookie
        elif isinstance(rotated, str) and rotated:
            self.csrf_token = rotated
        else:
            raise DemoFailure("Login did not rotate the CSRF token")
        self.assert_cookie_flags()
        return response

    def assert_cookie_flags(self) -> None:
        if self.last_headers is None:
            raise DemoFailure("Login response did not include response headers")
        cookies = self.last_headers.get_all("Set-Cookie", [])
        session = next((value for value in cookies if value.startswith("ot_session=")), None)
        csrf_cookie = next((value for value in cookies if value.startswith("ot_csrf=")), None)
        if session is None:
            raise DemoFailure("Login did not set the ot_session cookie")
        if "httponly" not in session.lower() or "samesite=lax" not in session.lower():
            raise DemoFailure("ot_session must be HttpOnly and SameSite=Lax")
        if self.base_url.startswith("https://") and "; secure" not in session.lower():
            raise DemoFailure("ot_session must be Secure when the backend uses HTTPS")
        if csrf_cookie is None or "samesite=lax" not in csrf_cookie.lower():
            raise DemoFailure("Login must set a SameSite=Lax ot_csrf cookie")
        if self.base_url.startswith("https://") and "; secure" not in csrf_cookie.lower():
            raise DemoFailure("ot_csrf must be Secure when the backend uses HTTPS")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise DemoFailure(message)


def utc_now() -> datetime:
    return datetime.now(UTC)


def iso_z(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def parse_time(value: Any, label: str) -> datetime:
    require(isinstance(value, str), f"{label} must be an ISO 8601 string")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise DemoFailure(f"{label} is not a valid ISO 8601 timestamp") from None
    require(parsed.tzinfo is not None, f"{label} must include a timezone")
    return parsed.astimezone(UTC)


def login(config: Config, account: Account, label: str, http_timeout: float) -> ApiClient:
    client = ApiClient(config.base_url, http_timeout)
    client.login(account)
    me = client.request("GET", "/api/v1/auth/me", 200, csrf=False)
    require(isinstance(me.get("id"), str), f"{label} /auth/me response has no user id")
    require(me.get("is_active") is True, f"{label} account is not active")
    print(f"PASS auth: {label} ({me.get('role', 'unknown role')})")
    return client


def verify_auth_negative_checks(config: Config, http_timeout: float) -> None:
    missing = ApiClient(config.base_url, http_timeout)
    missing.csrf()
    missing.request(
        "POST",
        "/api/v1/auth/login",
        403,
        {"email": config.candidate.email, "password": config.candidate.password},
        csrf=False,
    )
    require("ot_session" not in {cookie.name for cookie in missing.cookies}, "Missing CSRF issued a session")
    require(missing.last_error_code == "CSRF_FAILED", "Missing CSRF did not return CSRF_FAILED")
    print("PASS auth: mutation without CSRF is rejected")

    invalid = ApiClient(config.base_url, http_timeout)
    invalid.csrf()
    invalid.csrf_token = "invalid-token"
    invalid.request(
        "POST",
        "/api/v1/auth/login",
        403,
        {"email": config.candidate.email, "password": config.candidate.password},
    )
    require(invalid.last_error_code == "CSRF_FAILED", "Invalid CSRF did not return CSRF_FAILED")
    print("PASS auth: invalid CSRF is rejected")

    bad_password = ApiClient(config.base_url, http_timeout)
    bad_password.csrf()
    first = bad_password.request(
        "POST",
        "/api/v1/auth/login",
        401,
        {"email": config.candidate.email, "password": "incorrect-password"},
    )
    unknown = ApiClient(config.base_url, http_timeout)
    unknown.csrf()
    second = unknown.request(
        "POST",
        "/api/v1/auth/login",
        401,
        {"email": f"missing-{uuid.uuid4().hex}@example.com", "password": "incorrect-password"},
    )
    require(
        first.get("error", {}).get("code") == second.get("error", {}).get("code")
        and first.get("error", {}).get("message") == second.get("error", {}).get("message"),
        "Unknown-email and wrong-password errors do not use the same generic code and message",
    )
    print("PASS auth: failed-login responses are generic and identical")


def wait_for_job(client: ApiClient, job_id: str, options: Options) -> dict[str, Any]:
    require(isinstance(job_id, str) and job_id, "Offer submission did not return a job_id")
    deadline = time.monotonic() + options.offer_wait_seconds
    while True:
        job = client.request("GET", f"/api/v1/processing-jobs/{job_id}", 200, csrf=False)
        state = job.get("state")
        if state == "COMPLETED":
            return job
        if state == "FAILED":
            error = job.get("error")
            if isinstance(error, dict):
                source = error.get("source") or "unknown source"
                code = error.get("code") or "unknown error"
                raise DemoFailure(f"Offer processing job failed ({source}: {code})")
            raise DemoFailure("Offer processing job failed without error details")
        require(
            state in {"QUEUED", "PROCESSING"},
            f"Offer processing job returned unsupported state: {state}",
        )
        require(time.monotonic() < deadline, "Timed out waiting for Offer processing")
        time.sleep(options.poll_seconds)


def offer_detail(client: ApiClient, offer_id: str) -> dict[str, Any]:
    return client.request("GET", f"/api/v1/offers/{offer_id}", 200, csrf=False)


def wait_for_offer(
    client: ApiClient,
    offer_id: str,
    options: Options,
    expected_authenticity: str | None = None,
) -> dict[str, Any]:
    deadline = time.monotonic() + options.offer_wait_seconds
    while True:
        offer = offer_detail(client, offer_id)
        processing = offer.get("processing_status")
        authenticity = offer.get("authenticity_status")
        if processing == "FAILED":
            raise DemoFailure("Offer processing status is FAILED")
        if processing == "COMPLETED" and (
            expected_authenticity is None or authenticity == expected_authenticity
        ):
            return offer
        require(time.monotonic() < deadline, "Timed out waiting for the expected Offer status")
        time.sleep(options.poll_seconds)


def passport(client: ApiClient, offer_id: str) -> dict[str, Any]:
    return client.request("GET", f"/api/v1/offers/{offer_id}/verification", 200, csrf=False)


def evidence(client: ApiClient, offer_id: str) -> list[dict[str, Any]]:
    response = client.request("GET", f"/api/v1/offers/{offer_id}/evidence", 200, csrf=False)
    items = response.get("items")
    require(isinstance(items, list), "Evidence response has no items list")
    return items


def assert_passport_contract(report: dict[str, Any]) -> None:
    require(isinstance(report.get("authenticity"), dict), "Passport has no authenticity section")
    require(isinstance(report.get("lifecycle"), dict), "Passport has no lifecycle section")
    require(isinstance(report.get("processing"), dict), "Passport has no processing section")
    for key in ("verified", "not_verified", "evidence", "limitations"):
        require(isinstance(report.get(key), list), f"Passport has no {key} list")
    for row in report["evidence"]:
        require(isinstance(row, dict), "Passport evidence row is not an object")
        require(row.get("source"), "Passport evidence row has no source")
        require(row.get("observed_at"), "Passport evidence row has no observation time")
        require(row.get("limitation"), "Passport evidence row has no limitation")


def assert_compensation_hidden(offer: dict[str, Any], fields: set[str], label: str) -> None:
    visible_fields = offer.get("fields")
    require(isinstance(visible_fields, dict), f"{label}: Offer fields are not an object")
    leaked = fields.intersection(visible_fields)
    require(not leaked, f"{label}: unauthorized compensation fields were returned")
    require(offer.get("compensation_visible") is False, f"{label}: compensation_visible is not false")


def audit_rows(
    admin: ApiClient,
    *,
    subject_id: str | None = None,
    action: str | None = None,
) -> list[dict[str, Any]]:
    query: dict[str, Any] = {"limit": 100, "offset": 0}
    if subject_id:
        query["subject_id"] = subject_id
    if action:
        query["action"] = action
    response = admin.request(
        "GET",
        "/api/v1/admin/audit-logs?" + urllib.parse.urlencode(query),
        200,
        csrf=False,
    )
    items = response.get("items")
    require(isinstance(items, list), "Audit Log response has no items list")
    return items


def tenant_checks(
    candidate: ApiClient,
    enrolled_hr: ApiClient,
    non_enrolled_hr: ApiClient,
    enrolled_company_id: str,
    non_enrolled_company_id: str,
) -> None:
    for client, other_company, label in (
        (enrolled_hr, non_enrolled_company_id, "Enrolled HR"),
        (non_enrolled_hr, enrolled_company_id, "Non-enrolled HR"),
    ):
        client.request("GET", f"/api/v1/companies/{other_company}", (403, 404), csrf=False)
        client.request(
            "GET",
            f"/api/v1/companies/{other_company}/offers",
            (403, 404),
            csrf=False,
        )
    candidate.request("GET", "/api/v1/admin/audit-logs", 403, csrf=False)
    print("PASS authorization: cross-Company and Candidate-to-Admin access are rejected")


def create_consent_request(
    hr: ApiClient,
    offer_trust_id: str,
    purpose: str,
    fields: list[str],
    expires_at: str,
) -> dict[str, Any]:
    return hr.request(
        "POST",
        "/api/v1/consent-requests",
        201,
        {
            "offer_trust_id": offer_trust_id,
            "purpose": purpose,
            "requested_fields": fields,
            "expires_at": expires_at,
        },
    )


def consent_from_inbox(candidate: ApiClient, consent_id: str) -> dict[str, Any]:
    response = candidate.request("GET", "/api/v1/consents/inbox", 200, csrf=False)
    items = response.get("items")
    require(isinstance(items, list), "Consent inbox response has no items list")
    row = next((item for item in items if item.get("consent_id") == consent_id), None)
    require(row is not None, "Created Consent request is absent from the Candidate inbox")
    return row


def decide_consent(
    candidate: ApiClient,
    consent_id: str,
    fields: list[str],
) -> dict[str, Any]:
    return candidate.request(
        "POST",
        f"/api/v1/consents/{consent_id}/decision",
        200,
        {"decision": "APPROVED", "approved_fields": fields, "reason": None},
    )


def record_company_contact_consent(
    candidate: ApiClient,
    offer_id: str,
    fields: list[str],
    expires_at: str,
) -> dict[str, Any]:
    response = candidate.request(
        "POST",
        f"/api/v1/offers/{offer_id}/consents",
        201,
        {
            "purpose": "COMPANY_CONTACT",
            "requested_fields": fields,
            "expires_at": expires_at,
        },
    )
    consent_id = response.get("consent_id")
    require(isinstance(consent_id, str) and consent_id, "Company-contact Consent has no consent_id")
    require(response.get("state") == "APPROVED", "Candidate-recorded Company-contact Consent is not active")
    return response


def create_verification_request(
    candidate: ApiClient,
    offer_id: str,
    consent_id: str,
    recipient_email: str,
    company_id: str | None,
    fields: list[str],
) -> dict[str, Any]:
    return candidate.request(
        "POST",
        f"/api/v1/offers/{offer_id}/verification-request",
        202,
        {
            "consent_id": consent_id,
            "company_id": company_id,
            "recipient_email": recipient_email,
            "requested_fields": fields,
            "purpose": "Confirm offer terms for the OfferTrust demo",
        },
    )


def verification_request_id(hr: ApiClient, offer_trust_id: str) -> str:
    response = hr.request("GET", "/api/v1/verification-requests?limit=100", 200, csrf=False)
    items = response.get("items")
    require(isinstance(items, list), "Verification Request queue has no items list")
    row = next((item for item in items if item.get("offer_trust_id") == offer_trust_id), None)
    require(row is not None, "Created Verification Request is absent from the HR queue")
    request_id = row.get("id")
    require(isinstance(request_id, str) and request_id, "Verification Request queue row has no id")
    return request_id


def run_enrolled_path(
    config: Config,
    options: Options,
    candidate: ApiClient,
    hr: ApiClient,
    admin: ApiClient,
    run_id: str,
) -> None:
    me = hr.request("GET", "/api/v1/auth/me", 200, csrf=False)
    company_id = me.get("company_id")
    require(isinstance(company_id, str) and company_id, "Enrolled HR has no active Company ID")
    memberships = me.get("memberships")
    require(isinstance(memberships, list) and memberships, "Enrolled HR has no memberships")
    require(
        any(
            item.get("company_id") == company_id
            and item.get("is_active") is True
            and item.get("role") in {"COMPANY_ADMIN", "ISSUER"}
            for item in memberships
        ),
        "Enrolled HR lacks an active issuer or Company Admin membership",
    )
    company = hr.request("GET", f"/api/v1/companies/{company_id}", 200, csrf=False)
    legal_name = company.get("legal_name")
    require(isinstance(legal_name, str) and legal_name, "Enrolled Company has no legal name")
    profile = candidate.request("GET", "/api/v1/me/profile", 200, csrf=False)
    candidate_name = profile.get("full_name")
    require(isinstance(candidate_name, str) and candidate_name, "Candidate profile has no full name")

    issue_date = date.today()
    fields = {
        "candidate_email": config.candidate.email,
        "job_title": f"OfferTrust Demo Engineer {run_id.upper()}",
        "department": "Engineering",
        "employment_type": "FULL_TIME",
        "work_mode": "HYBRID",
        "currency": "INR",
        "ctc_paise": 120000000,
        "fixed_paise": 100000000,
        "variable_paise": 20000000,
        "joining_bonus_paise": None,
        "other_components_paise": None,
        "issue_date": issue_date.isoformat(),
        "acceptance_deadline": (issue_date + timedelta(days=14)).isoformat(),
        "joining_date": (issue_date + timedelta(days=30)).isoformat(),
        "issuer_name": me.get("full_name", "OfferTrust Demo HR"),
    }
    issuance = hr.request("POST", f"/api/v1/companies/{company_id}/offers", 201, fields)
    require(
        isinstance(issuance.get("offer_trust_id"), str)
        and issuance["offer_trust_id"].startswith("OT-"),
        "Issuance did not return an OfferTrust ID",
    )
    print(f"PASS enrolled: issued {issuance['offer_trust_id']}")
    issuance_offer_id = issuance.get("offer_id")
    require(isinstance(issuance_offer_id, str) and issuance_offer_id, "Issuance returned no Offer ID")
    issued = offer_detail(candidate, issuance_offer_id)
    require(issued.get("authenticity_status") == "VERIFIED", "HR-issued Offer is not VERIFIED")
    issued_report = passport(candidate, issuance_offer_id)
    require(
        issued_report["authenticity"].get("reason_code") == "ISSUANCE_RECORD_MATCH",
        "Issued Passport does not identify the issuance-record rule",
    )
    issued_rows = evidence(candidate, issuance_offer_id)
    require(
        any(row.get("source_type") == "ISSUANCE_RECORD" for row in issued_rows),
        "Issued Offer has no issuance-record Evidence",
    )
    print("PASS enrolled: issued Offer is VERIFIED with issuance Evidence")

    submission = {
        "company_legal_name": legal_name,
        "company_id": company_id,
        "cin": company.get("cin"),
        "website": company.get("website"),
        "gstin": company.get("gstin"),
        "hr_email": config.enrolled_hr.email,
        "candidate_full_name": candidate_name,
        "job_title": fields["job_title"],
        "department": fields["department"],
        "employment_type": fields["employment_type"],
        "work_mode": fields["work_mode"],
        "currency": fields["currency"],
        "ctc_paise": fields["ctc_paise"],
        "fixed_paise": fields["fixed_paise"],
        "variable_paise": fields["variable_paise"],
        "joining_bonus_paise": fields["joining_bonus_paise"],
        "other_components_paise": fields["other_components_paise"],
        "issue_date": fields["issue_date"],
        "acceptance_deadline": fields["acceptance_deadline"],
        "joining_date": fields["joining_date"],
        "document_id": None,
        "analysis_consent_id": None,
    }
    created = candidate.request("POST", "/api/v1/offers/structured", 202, submission)
    offer_id = created.get("offer_id")
    require(isinstance(offer_id, str) and offer_id, "Structured submission returned no offer_id")
    wait_for_job(candidate, created.get("job_id"), options)
    offer = wait_for_offer(candidate, offer_id, options, "PENDING_VERIFICATION")
    require(offer.get("lifecycle_status") == "OFFERED", "Duplicate Offer lifecycle is not OFFERED")
    flags = offer.get("review_flags") or []
    require(
        any(flag.get("reason_code") == "DUPLICATE_OFFER" for flag in flags),
        "Matching submission has no duplicate Review Flag",
    )
    report = passport(candidate, offer_id)
    assert_passport_contract(report)
    require(
        report["authenticity"].get("status") == "PENDING_VERIFICATION",
        "Duplicate submission changed authenticity automatically",
    )
    print("PASS enrolled: matching submission is flagged as duplicate without changing status")

    compensation = {"ctc_paise", "fixed_paise", "variable_paise"}
    assert_compensation_hidden(offer_detail(hr, offer_id), compensation, "Before Consent")
    requested = ["company_legal_name", "ctc_paise", "fixed_paise"]
    consent = create_consent_request(
        hr,
        offer["offer_trust_id"],
        "COMPENSATION_SHARING",
        requested,
        iso_z(utc_now() + timedelta(days=1)),
    )
    consent_id = consent.get("consent_id")
    require(isinstance(consent_id, str) and consent_id, "Consent request returned no consent_id")
    inbox_row = consent_from_inbox(candidate, consent_id)
    require(inbox_row.get("state") == "REQUESTED", "New Consent is not REQUESTED")
    assert_compensation_hidden(offer_detail(hr, offer_id), compensation, "Pending Consent")
    decided = decide_consent(candidate, consent_id, ["ctc_paise"])
    require(decided.get("state") == "APPROVED", "Candidate Consent decision was not approved")
    shared = offer_detail(hr, offer_id)
    require(shared.get("fields", {}).get("ctc_paise") == fields["ctc_paise"], "Approved CTC is not visible")
    require("fixed_paise" not in shared.get("fields", {}), "Unapproved fixed pay was disclosed")
    disclosed = audit_rows(admin, subject_id=offer_id, action="COMPENSATION_DISCLOSED")
    require(disclosed, "Compensation disclosure has no Audit Log row")
    print("PASS consent: only the approved field is disclosed and the disclosure is audited")

    candidate.request(
        "POST",
        f"/api/v1/consents/{consent_id}/revoke",
        200,
        {"reason": "OfferTrust integration check completed field-level sharing."},
    )
    assert_compensation_hidden(offer_detail(hr, offer_id), compensation, "After revocation")
    require(
        audit_rows(admin, subject_id=offer_id, action="COMPENSATION_DISCLOSED"),
        "Revocation erased the earlier disclosure Audit Log row",
    )
    print("PASS consent: revocation stops future disclosure and preserves audit history")


def run_non_enrolled_path(
    config: Config,
    options: Options,
    candidate: ApiClient,
    hr: ApiClient,
    admin: ApiClient,
    run_id: str,
    *,
    timeout_mode: str,
) -> None:
    me = hr.request("GET", "/api/v1/auth/me", 200, csrf=False)
    company_id = me.get("company_id")
    require(isinstance(company_id, str) and company_id, "Non-enrolled HR has no confirmation Company ID")
    profile = candidate.request("GET", "/api/v1/me/profile", 200, csrf=False)
    candidate_name = profile.get("full_name")
    require(isinstance(candidate_name, str) and candidate_name, "Candidate profile has no full name")
    issue_date = date.today()

    def submit(title: str) -> tuple[str, dict[str, Any]]:
        created = candidate.request(
            "POST",
            "/api/v1/offers/structured",
            202,
            {
                "company_legal_name": f"Northstar Demo Labs {run_id.upper()}",
                "company_id": None,
                "cin": "U72900KA2021PTC234567",
                "website": "northstar.example",
                "gstin": None,
                "hr_email": config.non_enrolled_hr.email,
                "candidate_full_name": candidate_name,
                "job_title": title,
                "department": "Engineering",
                "employment_type": "FULL_TIME",
                "work_mode": "REMOTE",
                "currency": "INR",
                "ctc_paise": 90000000,
                "fixed_paise": 75000000,
                "variable_paise": 15000000,
                "joining_bonus_paise": None,
                "other_components_paise": None,
                "issue_date": issue_date.isoformat(),
                "acceptance_deadline": (issue_date + timedelta(days=14)).isoformat(),
                "joining_date": (issue_date + timedelta(days=45)).isoformat(),
                "document_id": None,
                "analysis_consent_id": None,
            },
        )
        current_offer_id = created.get("offer_id")
        require(isinstance(current_offer_id, str) and current_offer_id, "Submission returned no offer_id")
        wait_for_job(candidate, created.get("job_id"), options)
        current_offer = wait_for_offer(candidate, current_offer_id, options, "PENDING_VERIFICATION")
        report = passport(candidate, current_offer_id)
        assert_passport_contract(report)
        require(report.get("limitations"), "Non-enrolled Passport has no limitations")
        rows = evidence(candidate, current_offer_id)
        for row in rows:
            require(row.get("source_type"), "Evidence row has no source type")
            require(row.get("retrieved_at"), "Evidence row has no retrieval time")
            require(row.get("limitation"), "Evidence row has no limitation")
        return current_offer_id, current_offer

    requested_fields = ["candidate_full_name", "job_title", "issue_date", "ctc_paise"]
    no_consent_id, _ = submit(f"OfferTrust No-Consent Engineer {run_id.upper()}")
    candidate.request(
        "POST",
        f"/api/v1/offers/{no_consent_id}/verification-request",
        403,
        {
            "consent_id": str(uuid.uuid4()),
            "company_id": company_id,
            "recipient_email": config.non_enrolled_hr.email,
            "requested_fields": requested_fields,
            "purpose": "This request must fail without an active Consent",
        },
    )
    require(candidate.last_error_code == "CONSENT_REQUIRED", "Missing Consent did not return CONSENT_REQUIRED")
    print("PASS consent: Verification Request creation is rejected without active Consent")

    offer_id, offer = submit(f"OfferTrust Non-Enrolled Engineer {run_id.upper()}")
    print(f"PASS non-enrolled: {offer['offer_trust_id']} is PENDING_VERIFICATION")
    contact = record_company_contact_consent(
        candidate,
        offer_id,
        requested_fields,
        iso_z(utc_now() + timedelta(days=1)),
    )
    contact_id = contact["consent_id"]
    created_request = create_verification_request(
        candidate,
        offer_id,
        contact_id,
        config.non_enrolled_hr.email,
        company_id,
        requested_fields,
    )
    require(created_request.get("state") == "AWAITING_RESPONSE", "Verification Request is not awaiting response")
    pending = wait_for_offer(candidate, offer_id, options, "PENDING_VERIFICATION")
    require(passport(candidate, offer_id)["authenticity"].get("status") == "PENDING_VERIFICATION", "Request advanced status without a response")
    request_id = verification_request_id(hr, pending["offer_trust_id"])
    response = hr.request(
        "POST",
        f"/api/v1/verification-requests/{request_id}/respond",
        200,
        {
            "outcome": "PARTIALLY_CONFIRMED",
            "confirmed_fields": ["candidate_full_name", "job_title", "issue_date"],
            "reason": "Compensation was not confirmed by the responding HR User.",
        },
    )
    require(response.get("state") == "PARTIALLY_CONFIRMED", "HR response was not partially confirmed")
    require(response.get("authenticity_status") == "PARTIALLY_VERIFIED", "Partial response did not produce PARTIALLY_VERIFIED")
    final = wait_for_offer(candidate, offer_id, options, "PARTIALLY_VERIFIED")
    require(final.get("authenticity_status") != "REJECTED", "Partial response produced REJECTED")
    print("PASS non-enrolled: partial Company Confirmation produces PARTIALLY_VERIFIED")

    if timeout_mode == "skip":
        print("SKIP timeout: timeout mode is explicitly set to skip")
        return

    timeout_offer_id, timeout_offer = submit(
        f"OfferTrust Timeout Engineer {run_id.upper()}"
    )
    timeout_contact = record_company_contact_consent(
        candidate,
        timeout_offer_id,
        requested_fields,
        iso_z(utc_now() + timedelta(days=1)),
    )
    timeout_contact_id = timeout_contact["consent_id"]
    timeout_request = create_verification_request(
        candidate,
        timeout_offer_id,
        timeout_contact_id,
        config.non_enrolled_hr.email,
        company_id,
        requested_fields,
    )
    expires_at = parse_time(timeout_request.get("expires_at"), "Verification Request expires_at")
    total_wait = (expires_at - utc_now()).total_seconds() + 1200
    require(
        total_wait <= options.timeout_wait_seconds,
        "Verification window is too long for --timeout-wait-seconds; configure a short test window or use --skip-timeout",
    )
    print(
        "WAIT timeout: checking real expiry and scheduler processing "
        f"(up to {total_wait / 60:.1f} minutes)"
    )
    deadline = time.monotonic() + total_wait
    while True:
        current = offer_detail(candidate, timeout_offer_id)
        if current.get("authenticity_status") == "UNVERIFIABLE":
            break
        require(current.get("authenticity_status") != "REJECTED", "Timeout produced automatic REJECTED")
        require(time.monotonic() < deadline, "Timed out waiting for UNVERIFIABLE after request expiry")
        time.sleep(options.poll_seconds)
    internal_request_id = verification_request_id(hr, timeout_offer["offer_trust_id"])
    expired_request = hr.request(
        "GET",
        f"/api/v1/verification-requests/{internal_request_id}",
        200,
        csrf=False,
    )
    require(expired_request.get("state") == "EXPIRED", "Expired Verification Request is not EXPIRED")
    timeout_report = passport(candidate, timeout_offer_id)
    assert_passport_contract(timeout_report)
    serialized = json.dumps(timeout_report).lower()
    require(
        "non-response" in serialized or "not a denial" in serialized,
        "Timeout Passport does not explain that non-response is not a denial",
    )
    timeout_audit = audit_rows(admin, subject_id=internal_request_id)
    require(
        any(
            "EXPIR" in str(row.get("action", "")).upper()
            or "TIMEOUT" in str(row.get("action", "")).upper()
            for row in timeout_audit
        ),
        "Request timeout has no expiry or timeout Audit Log row",
    )
    print("PASS timeout: unanswered request becomes UNVERIFIABLE, is audited, and never REJECTED")


def main() -> int:
    args = parse_args()
    options = Options(
        env_file=args.env_file,
        http_timeout=args.http_timeout,
        poll_seconds=args.poll_seconds,
        offer_wait_seconds=args.offer_wait_seconds,
        timeout_wait_seconds=args.timeout_wait_seconds,
        timeout_mode=args.timeout_mode,
    )
    config = load_config(args)
    require(config.base_url.startswith(("http://", "https://")), "Invalid backend URL")

    health = ApiClient(config.base_url, options.http_timeout)
    ready = health.request("GET", "/readyz", 200, csrf=False)
    require(ready.get("status") == "ready", "Backend readiness status is not ready")
    print("PASS backend: readiness check")

    verify_auth_negative_checks(config, options.http_timeout)
    candidate = login(config, config.candidate, "Candidate", options.http_timeout)
    enrolled_hr = login(config, config.enrolled_hr, "Enrolled HR", options.http_timeout)
    non_enrolled_hr = login(
        config, config.non_enrolled_hr, "Non-enrolled HR", options.http_timeout
    )
    admin = login(config, config.platform_admin, "Platform Admin", options.http_timeout)

    enrolled_company_id = enrolled_hr.request("GET", "/api/v1/auth/me", 200, csrf=False).get("company_id")
    non_enrolled_company_id = non_enrolled_hr.request("GET", "/api/v1/auth/me", 200, csrf=False).get("company_id")
    require(isinstance(enrolled_company_id, str), "Enrolled HR has no Company ID")
    require(isinstance(non_enrolled_company_id, str), "Non-enrolled HR has no Company ID")
    require(enrolled_company_id != non_enrolled_company_id, "Demo HR accounts must belong to different Companies")
    tenant_checks(
        candidate,
        enrolled_hr,
        non_enrolled_hr,
        enrolled_company_id,
        non_enrolled_company_id,
    )

    run_id = uuid.uuid4().hex[:10]
    run_enrolled_path(config, options, candidate, enrolled_hr, admin, run_id)
    run_non_enrolled_path(
        config,
        options,
        candidate,
        non_enrolled_hr,
        admin,
        run_id,
        timeout_mode=options.timeout_mode,
    )
    outcome = "timeout fixture skipped" if options.timeout_mode == "skip" else "timeout fixture passed"
    print(f"SUCCESS: OfferTrust HTTP integration checks passed ({outcome})")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except DemoFailure as error:
        print(f"FAIL: {error}", file=sys.stderr)
        raise SystemExit(1) from None
    except KeyboardInterrupt:
        print("INTERRUPTED", file=sys.stderr)
        raise SystemExit(130) from None
