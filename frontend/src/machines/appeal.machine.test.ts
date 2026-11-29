import { createActor, waitFor } from "xstate";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import { errorInfo } from "../lib/errors";

vi.mock("../api/endpoints", () => ({ api: { appeal: vi.fn() } }));
import { api } from "../api/endpoints";
import { appealMachine } from "./appeal.machine";

const input = { caseId: "FC-1", grounds: "", evidenceIds: [], decision: null, errorCode: null };

describe("appeal machine", () => {
  beforeEach(() => vi.clearAllMocks());

  it("blocks review until grounds meet the minimum length", () => {
    const actor = createActor(appealMachine, { input }).start();
    actor.send({ type: "SET_GROUNDS", grounds: "Too short" });
    actor.send({ type: "REVIEW" });
    expect(actor.getSnapshot().matches("draft")).toBe(true);
    actor.send({ type: "SET_GROUNDS", grounds: "The attached record belongs to another financial year." });
    actor.send({ type: "REVIEW" });
    expect(actor.getSnapshot().matches("reviewing")).toBe(true);
    actor.stop();
  });

  it("retains a canonical appeal failure and clears it on retry and success", async () => {
    vi.mocked(api.appeal)
      .mockRejectedValueOnce(new ApiError(422, "VALIDATION_FAILED", "The appeal could not be submitted.", { errors: [{ loc: ["grounds"], msg: "Grounds are too short." }] }, "req-appeal-1"))
      .mockResolvedValueOnce({});
    const actor = createActor(appealMachine, { input: { ...input, grounds: "The attached record belongs to another financial year." } }).start();

    actor.send({ type: "REVIEW" });
    actor.send({ type: "SUBMIT" });
    await waitFor(actor, (state) => state.matches("failure"));
    const info = errorInfo(actor.getSnapshot().context.error, "The appeal could not be submitted.");
    expect(info.code).toBe("VALIDATION_FAILED");
    expect(info.message).toBe("The appeal could not be submitted.");
    expect(info.requestId).toBe("req-appeal-1");
    expect(info.details.errors).toEqual([{ loc: ["grounds"], msg: "Grounds are too short." }]);

    actor.send({ type: "RETRY" });
    expect(actor.getSnapshot().matches("submitting")).toBe(true);
    expect(actor.getSnapshot().context.error).toBeNull();
    expect(actor.getSnapshot().context.errorCode).toBeNull();

    await waitFor(actor, (state) => state.matches("submitted"));
    expect(actor.getSnapshot().context.error).toBeNull();
    actor.stop();
  });
});
