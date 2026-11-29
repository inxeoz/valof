import { beforeEach, describe, expect, it, vi } from "vitest";
import { clearCsrfToken } from "./client";
import { createDocumentAnalysisConsent } from "./documentAnalysis";

describe("document analysis Consent API", () => {
  beforeEach(() => {
    clearCsrfToken();
    vi.stubGlobal("fetch", vi.fn());
  });

  it("posts the expiry to the candidate self-service endpoint with CSRF", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock
      .mockResolvedValueOnce(new Response(JSON.stringify({ csrf_token: "csrf-1" }), { status: 200, headers: { "Content-Type": "application/json" } }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ consent_id: "consent-1", id: "row-1", state: "APPROVED", expires_at: "2026-11-29T10:00:00Z" }), { status: 200, headers: { "Content-Type": "application/json" } }));

    const result = await createDocumentAnalysisConsent("2026-11-29T10:00:00Z");

    expect(result).toEqual({ consent_id: "consent-1", id: "row-1", state: "APPROVED", expires_at: "2026-11-29T10:00:00Z" });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    const [url, init] = fetchMock.mock.calls[1];
    expect(String(url)).toContain("/api/v1/consents/document-analysis");
    expect(init?.method).toBe("POST");
    expect(JSON.parse(String(init?.body))).toEqual({ expires_at: "2026-11-29T10:00:00Z" });
    expect((init?.headers as Headers).get("X-CSRF-Token")).toBe("csrf-1");
  });
});
