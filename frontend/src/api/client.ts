import type { Page } from "./types";

export function backendApiBase(value: unknown = import.meta.env.VITE_BACKEND_URL): string {
  if (typeof value !== "string" || !value.trim()) return "/api/v1";
  const backendUrl = value.trim().replace(/\/+$/, "");
  try {
    const parsed = new URL(backendUrl);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return "/api/v1";
  } catch {
    return "/api/v1";
  }
  return `${backendUrl}/api/v1`;
}

const API_BASE = backendApiBase();
let csrfToken: string | null = null;

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;
  readonly requestId?: string;

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}, requestId?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }
}

function fallbackCode(status: number): string {
  if (status === 400) return "VALIDATION_FAILED";
  if (status === 401) return "AUTH_UNAUTHORIZED";
  if (status === 403) return "AUTH_FORBIDDEN";
  if (status === 404) return "NOT_FOUND";
  if (status === 409) return "CONFLICT";
  if (status === 413) return "UPLOAD_TOO_LARGE";
  if (status === 415) return "UPLOAD_INVALID_TYPE";
  if (status === 422) return "VALIDATION_FAILED";
  if (status === 429) return "RATE_LIMITED";
  if (status === 502) return "EXTERNAL_UNAVAILABLE";
  if (status >= 500) return "PROCESSING_FAILED";
  return "REQUEST_FAILED";
}

async function readError(response: Response): Promise<ApiError> {
  const requestId = response.headers.get("X-Request-ID") ?? undefined;
  try {
    const body = (await response.json()) as { error?: { code?: unknown; message?: unknown; details?: unknown; request_id?: unknown } } | null;
    const error = body?.error;
    const details = error?.details && typeof error.details === "object" && !Array.isArray(error.details) ? error.details as Record<string, unknown> : {};
    return new ApiError(
      response.status,
      typeof error?.code === "string" && error.code ? error.code : fallbackCode(response.status),
      typeof error?.message === "string" && error.message ? error.message.slice(0, 500) : "The request could not be completed.",
      details,
      typeof error?.request_id === "string" ? error.request_id : requestId,
    );
  } catch {
    return new ApiError(response.status, fallbackCode(response.status), "The server returned an unexpected response.", {}, requestId);
  }
}

async function readSuccess<T>(response: Response): Promise<T> {
  try {
    return await response.json() as T;
  } catch {
    throw new ApiError(0, "INVALID_RESPONSE", "The server returned an unexpected response.", {}, response.headers.get("X-Request-ID") ?? undefined);
  }
}

async function fetchResponse(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(input, init);
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", "The server could not be reached. Check your connection and try again.");
  }
}

function csrfFromCookie(): string | null {
  if (new URL(API_BASE, window.location.origin).origin !== window.location.origin) return null;
  const cookie = document.cookie.split(";").map((item) => item.trim()).find((item) => item.startsWith("ot_csrf="));
  return cookie ? decodeURIComponent(cookie.slice("ot_csrf=".length)) : null;
}

function captureCsrfToken(response: Response): void {
  const token = response.headers.get("X-CSRF-Token") ?? csrfFromCookie();
  if (token) csrfToken = token;
}

async function csrf(): Promise<string> {
  if (csrfToken) return csrfToken;
  const current = csrfFromCookie();
  if (current) {
    csrfToken = current;
    return current;
  }
  const response = await fetchResponse(`${API_BASE}/auth/csrf`, { credentials: "include" });
  if (!response.ok) throw await readError(response);
  const body = await readSuccess<{ csrf_token?: unknown }>(response);
  if (typeof body?.csrf_token !== "string" || !body.csrf_token) {
    throw new ApiError(0, "INVALID_RESPONSE", "The server returned an unexpected response.", {}, response.headers.get("X-Request-ID") ?? undefined);
  }
  csrfToken = body.csrf_token;
  captureCsrfToken(response);
  return csrfToken;
}

export function clearCsrfToken() {
  csrfToken = null;
  document.cookie = "ot_csrf=; Max-Age=0; Path=/; SameSite=Lax";
}

interface RequestOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  query?: Record<string, string | number | boolean | undefined>;
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { body, query, headers, ...init } = options;
  const url = new URL(`${API_BASE}${path}`, window.location.origin);
  Object.entries(query ?? {}).forEach(([key, value]) => {
    if (value !== undefined && value !== "") url.searchParams.set(key, String(value));
  });
  const requestHeaders = new Headers(headers);
  requestHeaders.set("Accept", "application/json");
  if (body !== undefined && !(body instanceof FormData)) requestHeaders.set("Content-Type", "application/json");
  if (init.method && !["GET", "HEAD", "OPTIONS"].includes(init.method.toUpperCase())) {
    requestHeaders.set("X-CSRF-Token", await csrf());
  }
  const response = await fetchResponse(url, {
    ...init,
    credentials: "include",
    headers: requestHeaders,
    body: body === undefined || body instanceof FormData ? body as BodyInit : JSON.stringify(body),
  });
  if (!response.ok) {
    const error = await readError(response);
    if (error.status === 403 && error.code === "CSRF_FAILED") clearCsrfToken();
    throw error;
  }
  if (response.status === 204) {
    captureCsrfToken(response);
    return undefined as T;
  }
  const result = await readSuccess<T>(response);
  captureCsrfToken(response);
  return result;
}

export async function listRequest<T>(path: string, query: RequestOptions["query"] = {}): Promise<Page<T>> {
  const result = await apiRequest<Page<T> | T[]>(path, { query });
  return Array.isArray(result) ? { items: result, total: result.length, limit: result.length, offset: 0 } : result;
}
