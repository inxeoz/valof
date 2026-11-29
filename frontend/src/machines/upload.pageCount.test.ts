import { createActor, waitFor } from "xstate";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { uploadMachine } from "./upload.machine";

const { getDocument } = vi.hoisted(() => ({ getDocument: vi.fn() }));

vi.mock("pdfjs-dist/legacy/build/pdf.mjs", () => ({
  GlobalWorkerOptions: { workerSrc: "" },
  getDocument: (...args: unknown[]) => getDocument(...args),
}));
vi.mock("../api/endpoints", () => ({ api: { ingestQuote: vi.fn(), ingest: vi.fn(), job: vi.fn(), submitOffer: vi.fn() } }));
vi.mock("../api/documentAnalysis", () => ({ createDocumentAnalysisConsent: vi.fn() }));

import { api } from "../api/endpoints";
import { createDocumentAnalysisConsent } from "../api/documentAnalysis";

const uploadApi = vi.mocked(api);
const consentApi = vi.mocked(createDocumentAnalysisConsent);

describe("upload machine page count reuse", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubGlobal("crypto", { subtle: { digest: vi.fn().mockResolvedValue(new ArrayBuffer(32)) } });
    getDocument.mockReturnValue({ promise: Promise.resolve({ numPages: 3 }), destroy: vi.fn().mockResolvedValue(undefined) });
    consentApi.mockResolvedValue({ consent_id: "consent-1", id: "consent-row-1", state: "APPROVED", expires_at: "2099-01-01T01:00:00Z" });
    uploadApi.ingestQuote.mockResolvedValue({ quote_id: "quote-1", estimated_pages: 3, credits: 6, currency: "ADAPI_CREDITS", expires_at: "2099-01-01T00:00:00Z" });
  });

  it("parses a selected PDF once and sends the validated page count in the quote", async () => {
    const actor = createActor(uploadMachine).start();
    actor.send({ type: "SELECT_FILE", file: new File(["%PDF-1.7"], "offer.pdf", { type: "application/pdf" }) });
    await waitFor(actor, (state) => state.matches("consentReview"));
    expect(getDocument).toHaveBeenCalledTimes(1);
    expect(actor.getSnapshot().context.pageCount).toBe(3);

    actor.send({ type: "GRANT_CONSENT" });
    await waitFor(actor, (state) => state.matches("quoteReview") && state.context.quoteId === "quote-1");
    expect(getDocument).toHaveBeenCalledTimes(1);
    expect(uploadApi.ingestQuote).toHaveBeenCalledWith(expect.objectContaining({ page_count: 3 }));
    actor.stop();
  });

  it("clears the stored page count when a new file is selected or entry is reset", async () => {
    const actor = createActor(uploadMachine).start();
    actor.send({ type: "SELECT_FILE", file: new File(["%PDF-1.7"], "first.pdf", { type: "application/pdf" }) });
    await waitFor(actor, (state) => state.matches("consentReview"));
    expect(actor.getSnapshot().context.pageCount).toBe(3);

    actor.send({ type: "SWITCH_TO_STRUCTURED" });
    await waitFor(actor, (state) => state.matches("idle"));
    expect(actor.getSnapshot().context.pageCount).toBe(0);

    actor.send({ type: "SELECT_FILE", file: new File(["%PDF-1.7"], "second.pdf", { type: "application/pdf" }) });
    await waitFor(actor, (state) => state.matches("consentReview"));
    expect(getDocument).toHaveBeenCalledTimes(2);
    expect(actor.getSnapshot().context.pageCount).toBe(3);

    actor.send({ type: "SWITCH_TO_STRUCTURED" });
    await waitFor(actor, (state) => state.matches("idle"));
    expect(actor.getSnapshot().context.pageCount).toBe(0);
    actor.stop();
  });
});
