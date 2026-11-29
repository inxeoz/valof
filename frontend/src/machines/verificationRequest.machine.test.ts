import { createActor, waitFor } from "xstate";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import { errorInfo } from "../lib/errors";
import { verificationRequestMachine } from "./verificationRequest.machine";

vi.mock("../api/endpoints", () => ({ api: { requestVerification: vi.fn() } }));
import { api } from "../api/endpoints";

const input = { offerId: "offer-1", companyId: "company-1", requestedFields: ["job_title"], purpose: "Confirm issuance", consentId: null, recipientEmail: "", requestId: null, expiresAt: null, responseState: null, reason: "", errorCode: null };

describe("verification request machine", () => {
  beforeEach(() => vi.clearAllMocks());

  it("requires Consent before creating a request", () => {
    const actor = createActor(verificationRequestMachine, { input }).start();
    expect(actor.getSnapshot().matches("idle")).toBe(true);
    actor.send({ type: "OPEN", consentId: "", companyId: "company-1", recipientEmail: "", requestedFields: ["job_title"], purpose: "Confirm issuance" });
    expect(actor.getSnapshot().matches("awaitingConsent")).toBe(true);
    actor.stop();
  });

  it("creates a request and records a confirmed response", async () => {
    vi.mocked(api.requestVerification).mockResolvedValue({ request_id: "VR-1", state: "AWAITING_RESPONSE", expires_at: "2099-01-01T00:00:00Z", offer_trust_id: "OT-1" });
    const actor = createActor(verificationRequestMachine, { input }).start();
    actor.send({ type: "OPEN", consentId: "consent-1", companyId: "company-1", recipientEmail: "", requestedFields: ["job_title"], purpose: "Confirm issuance" });
    await waitFor(actor, (state) => state.matches("awaitingResponse"));
    actor.send({ type: "RESPONSE", state: "CONFIRMED" });
    expect(actor.getSnapshot().matches("confirmed")).toBe(true);
    actor.stop();
  });

  it("moves API failure to a retryable state", async () => {
    vi.mocked(api.requestVerification).mockRejectedValue(new Error("company unavailable"));
    const actor = createActor(verificationRequestMachine, { input }).start();
    actor.send({ type: "OPEN", consentId: "consent-1", companyId: "company-1", recipientEmail: "", requestedFields: ["job_title"], purpose: "Confirm issuance" });
    await waitFor(actor, (state) => state.matches("failure"));
    expect((actor.getSnapshot().context.error as Error).message).toBe("company unavailable");
    actor.send({ type: "RETRY" });
    expect(actor.getSnapshot().matches("creating")).toBe(true);
    actor.stop();
  });

  it("retains a canonical request failure and clears it on retry and success", async () => {
    vi.mocked(api.requestVerification)
      .mockRejectedValueOnce(new ApiError(400, "VALIDATION_FAILED", "Verification request was rejected.", { source: "HR", errors: [{ msg: "Purpose is required." }] }, "req-verify-1"))
      .mockResolvedValueOnce({ request_id: "VR-2", state: "AWAITING_RESPONSE", expires_at: "2099-01-01T00:00:00Z", offer_trust_id: "OT-1" });
    const actor = createActor(verificationRequestMachine, { input }).start();

    actor.send({ type: "OPEN", consentId: "consent-1", companyId: "company-1", recipientEmail: "", requestedFields: ["job_title"], purpose: "Confirm issuance" });
    await waitFor(actor, (state) => state.matches("failure"));
    const info = errorInfo(actor.getSnapshot().context.error, "The verification request could not be created.");
    expect(info.code).toBe("VALIDATION_FAILED");
    expect(info.requestId).toBe("req-verify-1");
    expect(info.details.source).toBe("HR");
    expect(info.details.errors).toEqual([{ msg: "Purpose is required." }]);

    actor.send({ type: "RETRY" });
    expect(actor.getSnapshot().matches("creating")).toBe(true);
    expect(actor.getSnapshot().context.error).toBeNull();
    expect(actor.getSnapshot().context.errorCode).toBeNull();

    await waitFor(actor, (state) => state.matches("awaitingResponse"));
    expect(actor.getSnapshot().context.requestId).toBe("VR-2");
    expect(actor.getSnapshot().context.error).toBeNull();
    actor.stop();
  });
});
