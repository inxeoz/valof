import logging
import re
import traceback
import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


class DomainError(Exception):
    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details or {}


ERROR_STATUS = {
    "VALIDATION_FAILED": 400,
    "STATE_CONFLICT": 400,
    "AUTH_UNAUTHORIZED": 401,
    "AUTH_INVALID_CREDENTIALS": 401,
    "CSRF_FAILED": 403,
    "AUTH_FORBIDDEN": 403,
    "TENANT_MISMATCH": 403,
    "CONSENT_REQUIRED": 403,
    "CONSENT_DENIED": 403,
    "CONSENT_EXPIRED": 403,
    "REGISTRY_RESTRICTED": 403,
    "NOT_FOUND": 404,
    "CONFLICT": 409,
    "UPLOAD_TOO_LARGE": 413,
    "UPLOAD_INVALID_TYPE": 415,
    "REVIEW_REASON_REQUIRED": 422,
    "RATE_LIMITED": 429,
    "PROCESSING_FAILED": 500,
    "EXTERNAL_UNAVAILABLE": 502,
    "EXTERNAL_QUOTE_REQUIRED": 502,
}

SAFE_VALIDATION_MESSAGES = frozenset({
    "invalid email address",
    "Password must be at least 12 characters and include a letter and a digit.",
    "date must use ISO YYYY-MM-DD format",
    "datetime must use ISO-8601 format",
    "money must be an integer paise amount or INR decimal string",
    "invalid money value",
    "money has more than two decimal places",
    "money cannot be negative",
    "approved_fields cannot be empty",
})
SAFE_MESSAGE_PREFIXES = (
    "Extra inputs are not permitted",
    "Field required",
    "Input should be",
    "String should have at least",
    "String should have at most",
)
SECRET_KEY = (
    "password|passwd|secret|token|api[_-]?key|apikey|authorization|bearer|dsn|database[_-]?url"
)
SECRET_PATTERNS = (
    re.compile(rf"(?i)({SECRET_KEY}\s*[:=]\s*)([^\s,;]+)"),
    re.compile(r"(?i)(\bbearer\s+)(\S+)"),
    re.compile(r"(?i)(\b[a-z][a-z0-9+.-]*://[^\s:/@]+:)([^\s/@]+)(@)"),
)


def redact_secrets(text: Any) -> str:
    value = str(text)
    for pattern in SECRET_PATTERNS:
        value = pattern.sub(lambda match: match.group(1) + "***" + (match.group(3) if match.lastindex == 3 else ""), value)
    return value


def safe_traceback(error: BaseException) -> str:
    return redact_secrets("".join(traceback.format_exception(type(error), error, error.__traceback__)))


def canonical_error(request_id: str, status: int, code: str, message: str, details: dict | None):
    if ERROR_STATUS.get(code) != status:
        logger.warning(
            "Rejected non-canonical error",
            extra={"request_id": request_id, "status": status, "code": code},
        )
        return 500, "PROCESSING_FAILED", "The request could not be completed. Try again.", {}
    return status, code, message, details or {}


def normalize_request_id(value: Any = None) -> str:
    if value:
        try:
            return str(uuid.UUID(str(value)))
        except (ValueError, TypeError, AttributeError):
            pass
    return new_request_id()


def error_response(request: Request, status: int, code: str, message: str, details: dict | None = None):
    request_id = normalize_request_id(getattr(request.state, "request_id", None))
    request.state.request_id = request_id
    status, code, message, details = canonical_error(request_id, status, code, message, details)
    return JSONResponse(
        status_code=status,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details,
                "request_id": request_id,
            }
        },
        headers={"Cache-Control": "no-store", "X-Request-ID": request_id},
    )


def safe_validation_message(value: Any) -> str:
    if not isinstance(value, str):
        return "This value is not valid."
    if value in SAFE_VALIDATION_MESSAGES:
        return value
    if value.startswith("Value error, ") and value.removeprefix("Value error, ") in SAFE_VALIDATION_MESSAGES:
        return value
    if any(value.startswith(prefix) for prefix in SAFE_MESSAGE_PREFIXES):
        return value[:200]
    return "This value is not valid."


def sanitize_validation_errors(errors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cleaned = []
    for error in errors:
        location = error.get("loc") or ()
        loc = [part for part in location if isinstance(part, str | int)][:10]
        error_type = error.get("type")
        cleaned.append({
            "loc": [str(part) for part in loc],
            "type": str(error_type) if isinstance(error_type, str) and re.fullmatch(r"[a-z_]+", error_type) else "value_error",
            "msg": safe_validation_message(error.get("msg")),
        })
    return cleaned


def new_request_id() -> str:
    return str(uuid.uuid4())


def install_error_handlers(app: FastAPI):
    @app.exception_handler(DomainError)
    async def domain_handler(request: Request, error: DomainError):
        return error_response(request, error.status, error.code, error.message, error.details)

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, error: RequestValidationError):
        return error_response(
            request,
            400,
            "VALIDATION_FAILED",
            "Check the highlighted fields and try again.",
            {"errors": sanitize_validation_errors(error.errors())},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_handler(request: Request, error: StarletteHTTPException):
        if error.status_code == 404:
            return error_response(
                request,
                404,
                "NOT_FOUND",
                "That resource was not found. Check the address and try again.",
            )
        if error.status_code == 405:
            return error_response(
                request,
                400,
                "VALIDATION_FAILED",
                "This method is not allowed for this resource. Check the request and try again.",
            )
        request_id = normalize_request_id(getattr(request.state, "request_id", None))
        logger.warning(
            "Unsupported framework error status",
            extra={"request_id": request_id, "status": error.status_code},
        )
        return error_response(
            request,
            500,
            "PROCESSING_FAILED",
            "The request could not be completed. Try again.",
        )

    @app.exception_handler(Exception)
    async def unexpected_handler(request: Request, error: Exception):
        request_id = normalize_request_id(getattr(request.state, "request_id", None))
        request.state.request_id = request_id
        logger.error(
            "Unhandled request failure\n%s",
            safe_traceback(error),
            extra={"request_id": request_id, "method": request.method, "path": request.url.path},
        )
        return error_response(
            request,
            500,
            "PROCESSING_FAILED",
            "The request could not be completed. Try again.",
        )
