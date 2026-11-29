import { createActor, waitFor } from "xstate";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import { errorCode, errorInfo } from "../lib/errors";
import { uploadMachine } from "./upload.machine";

vi.mock("../api/endpoints", () => ({ api: {
  ingestQuote: vi.fn(), ingest: vi.fn(), job: vi.fn(), submitOffer: vi.fn(),
} }));
vi.mock("../api/documentAnalysis", () => ({ createDocumentAnalysisConsent: vi.fn() }));
import { api } from "../api/endpoints";
import { createDocumentAnalysisConsent } from "../api/documentAnalysis";

const uploadApi = vi.mocked(api);
const consentApi = vi.mocked(createDocumentAnalysisConsent);

describe("upload machine", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubGlobal("crypto", { subtle: { digest: vi.fn().mockResolvedValue(new ArrayBuffer(32)) } });
    consentApi.mockResolvedValue({ consent_id: "consent-1", id: "consent-row-1", state: "APPROVED", expires_at: "2099-01-01T01:00:00Z" });
    uploadApi.ingestQuote.mockResolvedValue({ quote_id: "quote-1", estimated_pages: 1, credits: 2, currency: "ADAPI_CREDITS", expires_at: "2099-01-01T00:00:00Z" });
    uploadApi.ingest.mockResolvedValue({ document_id: "doc-1", quote_id: "quote-1", quote_credits: 2, offer_id: null, job_id: "job-1", processing_status: "QUEUED" });
    uploadApi.job.mockResolvedValue({ job_id: "job-1", job_type: "INGEST", state: "COMPLETED", attempts: 1, max_attempts: 3, extracted_fields: [{ field_name: "company_legal_name", value_text: "Acme" }], model_used: "beam-free", created_at: "2026-01-01T00:00:00Z" });
    uploadApi.submitOffer.mockResolvedValue({ offer_id: "offer-1", offer_trust_id: "OT-2026-000001", authenticity_status: "PENDING_VERIFICATION", lifecycle_status: "OFFERED", processing_status: "QUEUED", job_id: "job-2" });
  });

  it("moves from idle through quote, extraction and reviewed submission", async () => {
    const actor = createActor(uploadMachine).start();
    expect(actor.getSnapshot().matches("idle")).toBe(true);
    actor.send({ type: "SELECT_FILE", file: new File(["offer"], "offer.png", { type: "image/png" }) });
    await waitFor(actor, (state) => state.matches("consentReview"));
    expect(uploadApi.ingestQuote).not.toHaveBeenCalled();
    actor.send({ type: "GRANT_CONSENT" });
    await waitFor(actor, (state) => state.matches("quoteReview") && state.context.quoteId === "quote-1");
    expect(consentApi).toHaveBeenCalledWith(expect.stringMatching(/^\d{4}-\d{2}-\d{2}T.*Z$/));
    expect(uploadApi.ingestQuote).toHaveBeenCalledWith(expect.objectContaining({ analysis_consent_id: "consent-1" }));
    actor.send({ type: "CONFIRM_QUOTE" });
    await waitFor(actor, (state) => state.matches("reviewingFields"));
    for (const [field, value] of Object.entries({ company_legal_name: "Acme", candidate_full_name: "Asha", job_title: "Engineer", currency: "INR", issue_date: "2026-11-29" })) actor.send({ type: "FIELD_CONFIRMED", field, value });
    actor.send({ type: "SUBMIT" });
    await waitFor(actor, (state) => state.matches("success"));
    expect(actor.getSnapshot().context.resultOfferId).toBe("offer-1");
    actor.stop();
  });

  it("rejects an invalid MIME type", async () => {
    const actor = createActor(uploadMachine).start();
    actor.send({ type: "SELECT_FILE", file: new File(["text"], "offer.txt", { type: "text/plain" }) });
    await waitFor(actor, (state) => state.matches("failure"));
    expect(actor.getSnapshot().context.errorCode).toBe("UPLOAD_INVALID_TYPE");
    actor.stop();
  });

  it("maps quote failure to a recoverable external error", async () => {
    uploadApi.ingestQuote.mockRejectedValue(new Error("quote unavailable"));
    const actor = createActor(uploadMachine).start();
    actor.send({ type: "SELECT_FILE", file: new File(["offer"], "offer.png", { type: "image/png" }) });
    await waitFor(actor, (state) => state.matches("consentReview"));
    actor.send({ type: "GRANT_CONSENT" });
    await waitFor(actor, (state) => state.matches("failure"));
    expect(actor.getSnapshot().context.errorCode).toBe("EXTERNAL_UNAVAILABLE");
    actor.stop();
  });

  it("converts extracted paise to rupees for review and back to paise on submit", async () => {
    uploadApi.job.mockResolvedValue({ job_id: "job-1", job_type: "INGEST", state: "COMPLETED", attempts: 1, max_attempts: 3, extracted_fields: [
      { field_name: "company_legal_name", value_text: "Acme" },
      { field_name: "candidate_full_name", value_text: "Asha R." },
      { field_name: "job_title", value_text: "Software Engineer" },
      { field_name: "currency", value_text: "INR" },
      { field_name: "issue_date", value_text: "2026-11-29" },
      { field_name: "ctc_paise", value_text: "120000000" },
    ], model_used: "beam-free", created_at: "2026-01-01T00:00:00Z" });
    const actor = createActor(uploadMachine).start();
    actor.send({ type: "SELECT_FILE", file: new File(["offer"], "offer.png", { type: "image/png" }) });
    await waitFor(actor, (state) => state.matches("consentReview"));
    actor.send({ type: "GRANT_CONSENT" });
    await waitFor(actor, (state) => state.matches("quoteReview") && state.context.quoteId === "quote-1");
    actor.send({ type: "CONFIRM_QUOTE" });
    await waitFor(actor, (state) => state.matches("reviewingFields"));
    expect(actor.getSnapshot().context.confirmedFields.ctc_paise).toBe("1200000");
    actor.send({ type: "FIELD_CONFIRMED", field: "ctc_paise", value: "1300000" });
    actor.send({ type: "SUBMIT" });
    await waitFor(actor, (state) => state.matches("success"));
    expect(uploadApi.submitOffer).toHaveBeenCalledWith(expect.objectContaining({ ctc_paise: 130000000, document_id: "doc-1", analysis_consent_id: "consent-1" }));
    expect(actor.getSnapshot().context.confirmedFields).toEqual({});
    actor.stop();
  });

  it("submits the reviewed extracted paise value without multiplying it twice", async () => {
    uploadApi.job.mockResolvedValue({ job_id: "job-1", job_type: "INGEST", state: "COMPLETED", attempts: 1, max_attempts: 3, extracted_fields: [
      { field_name: "company_legal_name", value_text: "Acme" },
      { field_name: "candidate_full_name", value_text: "Asha R." },
      { field_name: "job_title", value_text: "Software Engineer" },
      { field_name: "currency", value_text: "INR" },
      { field_name: "issue_date", value_text: "2026-11-29" },
      { field_name: "ctc_paise", value_text: "120000000" },
    ], model_used: "beam-free", created_at: "2026-01-01T00:00:00Z" });
    const actor = createActor(uploadMachine).start();
    actor.send({ type: "SELECT_FILE", file: new File(["offer"], "offer.png", { type: "image/png" }) });
    await waitFor(actor, (state) => state.matches("consentReview"));
    actor.send({ type: "GRANT_CONSENT" });
    await waitFor(actor, (state) => state.matches("quoteReview") && state.context.quoteId === "quote-1");
    actor.send({ type: "CONFIRM_QUOTE" });
    await waitFor(actor, (state) => state.matches("reviewingFields"));
    actor.send({ type: "SUBMIT" });
    await waitFor(actor, (state) => state.matches("success"));
    expect(uploadApi.submitOffer).toHaveBeenCalledWith(expect.objectContaining({ ctc_paise: 120000000 }));
    actor.stop();
  });

  it("keeps structured entry available when Consent creation fails", async () => {
    consentApi.mockRejectedValue(new Error("consent service unavailable"));
    const actor = createActor(uploadMachine).start();
    actor.send({ type: "SELECT_FILE", file: new File(["offer"], "offer.png", { type: "image/png" }) });
    await waitFor(actor, (state) => state.matches("consentReview"));
    actor.send({ type: "GRANT_CONSENT" });
    await waitFor(actor, (state) => state.matches("failure"));
    expect(actor.getSnapshot().context.errorCode).toBe("CONSENT_REQUIRED");
    expect(uploadApi.ingestQuote).not.toHaveBeenCalled();
    actor.send({ type: "SWITCH_TO_STRUCTURED" });
    await waitFor(actor, (state) => state.matches("idle"));
    expect(actor.getSnapshot().context.analysisConsentId).toBeNull();
    expect(actor.getSnapshot().context.confirmedFields).toEqual({});
    actor.stop();
  });

  it("retains worker code, source and job correlation, then clears them on retry", async () => {
    uploadApi.ingest.mockResolvedValue({ document_id: "doc-1", quote_id: "quote-1", quote_credits: 2, offer_id: null, job_id: "job-77", processing_status: "QUEUED" });
    uploadApi.job.mockRejectedValueOnce(new ApiError(0, "PROCESSING_FAILED", "Document extraction failed.", {
      source: "WORKER",
      job_id: "job-77",
      request_id: "req-worker-77",
      trace: "worker stack trace secret",
    }));
    const actor = createActor(uploadMachine).start();
    actor.send({ type: "SELECT_FILE", file: new File(["offer"], "offer.png", { type: "image/png" }) });
    await waitFor(actor, (state) => state.matches("consentReview"));
    actor.send({ type: "GRANT_CONSENT" });
    await waitFor(actor, (state) => state.matches("quoteReview"));
    actor.send({ type: "CONFIRM_QUOTE" });
    await waitFor(actor, (state) => state.matches("failure"));

    const info = errorInfo(actor.getSnapshot().context.error, "Document extraction failed.");
    expect(info.code).toBe("PROCESSING_FAILED");
    expect(info.message).toBe("Document extraction failed.");
    expect(info.details.source).toBe("WORKER");
    expect(info.jobId).toBe("job-77");
    expect(info.requestId).toBe("req-worker-77");
    expect(actor.getSnapshot().context.jobId).toBe("job-77");

    actor.send({ type: "RETRY" });
    expect(actor.getSnapshot().matches("extracting")).toBe(true);
    expect(actor.getSnapshot().context.error).toBeNull();
    expect(actor.getSnapshot().context.errorCode).toBeNull();
    await waitFor(actor, (state) => state.matches("reviewingFields"));
    expect(actor.getSnapshot().context.error).toBeNull();
    actor.stop();
  });

  it("keeps a canonical quote failure instead of collapsing it into a local upload label", async () => {
    uploadApi.ingestQuote.mockRejectedValue(new ApiError(413, "UPLOAD_TOO_LARGE", "The file is too large.", { errors: [{ msg: "File exceeds 10 MB." }] }, "req-quote-1"));
    const actor = createActor(uploadMachine).start();
    actor.send({ type: "SELECT_FILE", file: new File(["offer"], "offer.png", { type: "image/png" }) });
    await waitFor(actor, (state) => state.matches("consentReview"));
    actor.send({ type: "GRANT_CONSENT" });
    await waitFor(actor, (state) => state.matches("failure"));

    const info = errorInfo(actor.getSnapshot().context.error, "The quote could not be created.");
    expect(info.code).toBe("UPLOAD_TOO_LARGE");
    expect(info.requestId).toBe("req-quote-1");
    expect(info.details.errors).toEqual([{ msg: "File exceeds 10 MB." }]);
    expect(errorCode(actor.getSnapshot().context.error, "EXTERNAL_UNAVAILABLE")).toBe("UPLOAD_TOO_LARGE");
    expect(actor.getSnapshot().context.errorCode).toBe("UPLOAD_TOO_LARGE");
    actor.stop();
  });
});
