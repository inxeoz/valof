import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiRequest, backendApiBase, clearCsrfToken } from "./client";

function errorResponse(status: number, error: unknown, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify({ error }), { status, headers: { "Content-Type": "application/json", ...headers } });
}

async function failedRequest(path: string, options: Parameters<typeof apiRequest>[1] = {}): Promise<unknown> {
  return apiRequest(path, options).catch((error: unknown) => error);
}

describe("backendApiBase", () => {
  it("uses same-origin API routes when no backend URL is configured", () => {
    expect(backendApiBase("")).toBe("/api/v1");
    expect(backendApiBase(undefined)).toBe("/api/v1");
  });

  it("normalizes an absolute backend origin without duplicating slashes", () => {
    expect(backendApiBase(" https://api.example.com/ ")).toBe("https://api.example.com/api/v1");
  });

  it("rejects invalid or non-HTTP backend URLs", () => {
    expect(backendApiBase("not-a-url")).toBe("/api/v1");
    expect(backendApiBase("file:///tmp/api")).toBe("/api/v1");
  });
});

describe("apiRequest errors", () => {
  beforeEach(() => {
    clearCsrfToken();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("keeps a canonical envelope with details and prefers its request ID over the header", async () => {
    const fetchMock = vi.fn().mockResolvedValue(errorResponse(400, {
      code: "VALIDATION_FAILED",
      message: "Offer could not be saved.",
      details: { errors: [{ loc: ["body", "job_title"], msg: "Job title is required." }] },
      request_id: "req-envelope-1",
    }, { "X-Request-ID": "req-header-1" }));
    vi.stubGlobal("fetch", fetchMock);

    const error = await failedRequest("/offers");

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 400,
      code: "VALIDATION_FAILED",
      message: "Offer could not be saved.",
      details: { errors: [{ loc: ["body", "job_title"], msg: "Job title is required." }] },
      requestId: "req-envelope-1",
    });
  });

  it("keeps rate-limit code and message with the header request ID", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(errorResponse(429, { code: "RATE_LIMITED", message: "Too many requests." }, { "X-Request-ID": "req-rate-1" })));

    const error = await failedRequest("/offers");

    expect(error).toMatchObject({ status: 429, code: "RATE_LIMITED", message: "Too many requests.", requestId: "req-rate-1" });
  });

  it("uses a canonical status fallback and header correlation when the envelope omits a code", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(errorResponse(500, { message: "Save failed." }, { "X-Request-ID": "req-server-1" })));

    const error = await failedRequest("/offers");

    expect(error).toMatchObject({ status: 500, code: "PROCESSING_FAILED", message: "Save failed.", requestId: "req-server-1", details: {} });
  });

  it("falls back safely on a malformed error body without losing header correlation", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("not json", { status: 400, headers: { "X-Request-ID": "req-malformed-1" } })));

    const error = await failedRequest("/offers");

    expect(error).toMatchObject({ status: 400, code: "VALIDATION_FAILED", message: "The server returned an unexpected response.", requestId: "req-malformed-1", details: {} });
  });

  it("reports malformed successful JSON as an invalid response", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("not json", { status: 200, headers: { "X-Request-ID": "req-success-1" } })));

    const error = await failedRequest("/offers");

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 0, code: "INVALID_RESPONSE", message: "The server returned an unexpected response.", requestId: "req-success-1" });
  });

  it("turns a network rejection into a retryable ApiError", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));

    const error = await failedRequest("/offers");

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 0, code: "NETWORK_ERROR", details: {} });
    expect((error as Error).message).toContain("Check your connection");
  });

  it("clears the CSRF token only for a CSRF_FAILED 403", async () => {
    document.cookie = "ot_csrf=csrf-1; Path=/";
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(errorResponse(403, { code: "CSRF_FAILED", message: "Invalid token." }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ csrf_token: "csrf-2" }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ ok: true }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    const error = await failedRequest("/offers/structured", { method: "POST", body: {} });

    expect(error).toMatchObject({ status: 403, code: "CSRF_FAILED" });
    expect(document.cookie).not.toContain("ot_csrf=csrf-1");
    await apiRequest("/offers/structured", { method: "POST", body: {} });
    expect(fetchMock.mock.calls[1][0]).toContain("/auth/csrf");
    expect((fetchMock.mock.calls[2][1].headers as Headers).get("X-CSRF-Token")).toBe("csrf-2");
  });

  it("keeps the CSRF token for a domain 403 and reuses it on the next mutation", async () => {
    document.cookie = "ot_csrf=domain-token; Path=/";
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(errorResponse(403, { code: "AUTH_FORBIDDEN", message: "Access denied." }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ ok: true }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    const error = await failedRequest("/offers/structured", { method: "POST", body: {} });

    expect(error).toMatchObject({ status: 403, code: "AUTH_FORBIDDEN" });
    expect(document.cookie).toContain("ot_csrf=domain-token");
    await apiRequest("/offers/structured", { method: "POST", body: {} });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect((fetchMock.mock.calls[1][1].headers as Headers).get("X-CSRF-Token")).toBe("domain-token");
  });
});

describe("apiRequest CSRF rotation", () => {
  beforeEach(() => {
    document.cookie = "ot_csrf=; Max-Age=0; Path=/";
    clearCsrfToken();
  });

  it("uses the session-bound CSRF cookie after login rotates it", async () => {
    document.cookie = "ot_csrf=public-token";
    const fetchMock = vi.fn()
      .mockImplementationOnce(async () => {
        document.cookie = "ot_csrf=session-token";
        return new Response(JSON.stringify({ user_id: "u1" }), { status: 200 });
      })
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);

    await apiRequest("/auth/login", { method: "POST", body: { email: "a@example.com", password: "secret" } });
    await apiRequest("/auth/logout", { method: "POST" });

    expect(fetchMock).toHaveBeenCalledTimes(2);
    const logoutHeaders = fetchMock.mock.calls[1][1].headers as Headers;
    expect(logoutHeaders.get("X-CSRF-Token")).toBe("session-token");
    vi.unstubAllGlobals();
  });

  it("captures a rotated CSRF token from the login response header", async () => {
    document.cookie = "ot_csrf=public-token; Path=/";
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({ user_id: "u1" }), { status: 200, headers: { "X-CSRF-Token": "session-token" } }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);

    await apiRequest("/auth/login", { method: "POST", body: {} });
    await apiRequest("/auth/logout", { method: "POST" });

    const logoutHeaders = fetchMock.mock.calls[1][1].headers as Headers;
    expect(logoutHeaders.get("X-CSRF-Token")).toBe("session-token");
    vi.unstubAllGlobals();
  });

  it("fetches a fresh public token after logout clears the session cookie", async () => {
    document.cookie = "ot_csrf=session-token";
    clearCsrfToken();
    const fetchMock = vi.fn()
      .mockImplementationOnce(async () => {
        document.cookie = "ot_csrf=public-token";
        return new Response(JSON.stringify({ csrf_token: "public-token" }), { status: 200 });
      })
      .mockResolvedValueOnce(new Response(JSON.stringify({ user_id: "u1" }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await apiRequest("/auth/login", { method: "POST", body: { email: "a@example.com", password: "secret" } });

    expect(fetchMock.mock.calls[0][0]).toContain("/auth/csrf");
    const loginHeaders = fetchMock.mock.calls[1][1].headers as Headers;
    expect(loginHeaders.get("X-CSRF-Token")).toBe("public-token");
    vi.unstubAllGlobals();
  });
});
