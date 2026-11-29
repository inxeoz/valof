import { createActor, waitFor } from "xstate";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import { errorInfo } from "../lib/errors";

vi.mock("../api/endpoints", () => ({ api: { consentDecision: vi.fn().mockResolvedValue({}), revokeConsent: vi.fn().mockResolvedValue({}) } }));
import { api } from "../api/endpoints";
import { consentMachine } from "./consent.machine";

const input = { consentId: "CR-1", requesterName: "HR", companyName: "Acme", purpose: "COMPENSATION_SHARING", requestedFields: ["ctc_paise", "fixed_paise"], selectedFields: [], expiresAt: "2099-01-01T00:00:00Z", decision: null, reason: "", errorCode: null };

describe("consent machine", () => {
  beforeEach(() => vi.clearAllMocks());

  it("does not approve without an explicit field selection", () => {
    const actor = createActor(consentMachine, { input }).start();
    actor.send({ type: "APPROVE" });
    expect(actor.getSnapshot().matches("awaitingDecision")).toBe(true);
    actor.stop();
  });

  it("permits revocation only after approval and before expiry", () => {
    const actor = createActor(consentMachine, { input: { ...input, selectedFields: ["fixed_paise"], decision: "APPROVED" } }).start();
    expect(actor.getSnapshot().matches("approved")).toBe(true);
    actor.send({ type: "REVOKE", reason: "No longer needed" });
    expect(actor.getSnapshot().matches("revoking")).toBe(true);
    actor.stop();
  });

  it("uses the revoke event reason and retries a failed revoke from Approved", async () => {
    vi.mocked(api.revokeConsent).mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce({});
    const actor = createActor(consentMachine, { input: { ...input, selectedFields: ["fixed_paise"], decision: "APPROVED" } }).start();

    actor.send({ type: "REVOKE", reason: "No longer needed" });
    await waitFor(actor, (state) => state.matches("failure"));
    expect(api.revokeConsent).toHaveBeenCalledWith("CR-1", "No longer needed");

    actor.send({ type: "RETRY" });
    expect(actor.getSnapshot().matches("approved")).toBe(true);
    actor.send({ type: "REVOKE", reason: "No longer needed" });
    await waitFor(actor, (state) => state.matches("revoked"));
    expect(api.revokeConsent).toHaveBeenLastCalledWith("CR-1", "No longer needed");
    actor.stop();
  });

  it("retains a canonical decision failure and clears it on retry and success", async () => {
    vi.mocked(api.consentDecision)
      .mockRejectedValueOnce(new ApiError(409, "STATE_CONFLICT", "This Consent was already decided.", { source: "HR" }, "req-consent-1"))
      .mockResolvedValueOnce({});
    const actor = createActor(consentMachine, { input: { ...input, selectedFields: ["ctc_paise"] } }).start();

    actor.send({ type: "APPROVE" });
    await waitFor(actor, (state) => state.matches("failure"));
    const info = errorInfo(actor.getSnapshot().context.error, "The decision could not be saved.");
    expect(info.code).toBe("STATE_CONFLICT");
    expect(info.message).toBe("This Consent was already decided.");
    expect(info.requestId).toBe("req-consent-1");
    expect(info.details.source).toBe("HR");

    actor.send({ type: "RETRY" });
    expect(actor.getSnapshot().matches("awaitingDecision")).toBe(true);
    expect(actor.getSnapshot().context.error).toBeNull();
    expect(actor.getSnapshot().context.errorCode).toBeNull();

    actor.send({ type: "APPROVE" });
    await waitFor(actor, (state) => state.matches("approved"));
    expect(actor.getSnapshot().context.error).toBeNull();
    actor.stop();
  });
});
