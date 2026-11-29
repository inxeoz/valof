import { assign, fromPromise, setup } from "xstate";
import { api } from "../api/endpoints";
import { ApiError } from "../api/client";
import { createDocumentAnalysisConsent } from "../api/documentAnalysis";
import type { OfferFields } from "../api/types";
import { rupeesToPaise } from "../lib/format";
import { errorCode } from "../lib/errors";

const MAX_BYTES = 10 * 1024 * 1024;
const ALLOWED_TYPES = ["application/pdf", "image/png", "image/jpeg"];
const CONSENT_TTL_MS = 60 * 60 * 1000;
const PAISE_FIELDS = new Set(["ctc_paise", "fixed_paise", "variable_paise", "joining_bonus_paise", "other_components_paise"]);

export function paiseToRupeesInput(value: string): string {
  const cleaned = value.replaceAll(",", "").trim();
  if (!/^\d+(?:\.\d+)?$/.test(cleaned)) return value;
  return String(Number(cleaned) / 100);
}

function reviewedFromJob(fields: { field_name: string; value_text: string | null }[]): Record<string, string> {
  return Object.fromEntries(fields.map((field) => {
    const value = field.value_text ?? "";
    return [field.field_name, PAISE_FIELDS.has(field.field_name) ? paiseToRupeesInput(value) : value];
  }));
}

async function sha256(file: File): Promise<string> {
  const bytes = await file.arrayBuffer();
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest)).map((b) => b.toString(16).padStart(2, "0")).join("");
}

async function pageCount(file: File): Promise<number> {
  if (file.type !== "application/pdf") return 1;
  const pdfjs = await import("pdfjs-dist/legacy/build/pdf.mjs");
  pdfjs.GlobalWorkerOptions.workerSrc = new URL("pdfjs-dist/legacy/build/pdf.worker.min.mjs", import.meta.url).toString();
  const task = pdfjs.getDocument({ data: await file.arrayBuffer(), useSystemFonts: true });
  const document = await task.promise;
  const count = document.numPages;
  await task.destroy();
  return count;
}

export interface UploadContext {
  file: File | null;
  mimeType: string | null;
  sizeBytes: number;
  sha256: string | null;
  pageCount: number;
  quoteId: string | null;
  quoteCredits: number;
  documentId: string | null;
  jobId: string | null;
  extractedFields: OfferFields;
  confirmedFields: Record<string, string>;
  modelUsed: string | null;
  errorCode: string | null;
  error?: unknown;
  attempts: number;
  analysisConsentId: string | null;
  consentExpiresAt: string | null;
  resultOfferId: string | null;
  completion: "reviewed" | null;
  previousState: "idle" | "consentReview" | "quoteReview" | "quoting" | "uploading" | "extracting" | "reviewingFields";
}

const initialContext: UploadContext = {
  file: null, mimeType: null, sizeBytes: 0, sha256: null, pageCount: 0, quoteId: null, quoteCredits: 0,
  documentId: null, jobId: null, extractedFields: {}, confirmedFields: {}, modelUsed: null,
  errorCode: null, error: null, attempts: 0, analysisConsentId: null, consentExpiresAt: null,
  resultOfferId: null, completion: null, previousState: "idle",
};

const canRetry = (state: UploadContext["previousState"]) => ({ context }: { context: UploadContext }) => context.previousState === state && context.attempts < 2;

const clearSensitive: Partial<UploadContext> = {
  file: null, sha256: null, pageCount: 0, extractedFields: {}, confirmedFields: {}, analysisConsentId: null, consentExpiresAt: null,
};

export const uploadMachine = setup({
  types: {
    context: {} as UploadContext,
    input: {} as UploadContext,
    events: {} as
      | { type: "SELECT_FILE"; file: File }
      | { type: "VALIDATE_OK"; hash: string }
      | { type: "VALIDATE_FAIL"; code: string }
      | { type: "GRANT_CONSENT" }
      | { type: "REQUEST_QUOTE" }
      | { type: "QUOTE_RECEIVED"; quoteId: string; credits: number }
      | { type: "QUOTE_FAILED"; code: string }
      | { type: "CONFIRM_QUOTE" }
      | { type: "CANCEL" }
      | { type: "UPLOAD_ACCEPTED"; documentId: string; jobId: string; fields?: OfferFields; modelUsed?: string }
      | { type: "UPLOAD_FAILED"; code: string }
      | { type: "EXTRACT_DONE"; fields: OfferFields; modelUsed?: string }
      | { type: "EXTRACT_FAILED"; code: string }
      | { type: "FIELD_CONFIRMED"; field: string; value: string }
      | { type: "FIELD_CLEARED"; field: string }
      | { type: "SUBMIT" }
      | { type: "SUBMIT_OK"; offerId: string }
      | { type: "SUBMIT_FAILED"; code: string }
      | { type: "RETRY" }
      | { type: "SWITCH_TO_STRUCTURED" }
      | { type: "RESET" },
  },
  guards: {
    withinSizeLimit: ({ context }) => context.sizeBytes <= MAX_BYTES,
    allowedMime: ({ context }) => !!context.mimeType && ALLOWED_TYPES.includes(context.mimeType),
    documentAnalysisConsentGranted: ({ context }) => !!context.analysisConsentId,
    quoteAvailable: ({ context }) => context.quoteCredits > 0 && !!context.quoteId,
    hasJobId: ({ context }) => !!context.jobId,
    isRetryable: ({ context }) => context.attempts < 2,
    retryConsent: canRetry("consentReview"),
    retryQuote: ({ context }) => (context.previousState === "quoting" || context.previousState === "quoteReview") && context.attempts < 2,
    retryUpload: canRetry("uploading"),
    retryExtract: canRetry("extracting"),
    retryReview: canRetry("reviewingFields"),
    retryIdle: canRetry("idle"),
    allRequiredFieldsReviewed: ({ context }) => ["company_legal_name", "candidate_full_name", "job_title", "currency", "issue_date"].every((field) => !!context.confirmedFields[field]?.trim()),
  },
  actors: {
    createConsent: fromPromise(async () => {
      const consent = await createDocumentAnalysisConsent(new Date(Date.now() + CONSENT_TTL_MS).toISOString());
      if (consent.state !== "APPROVED" || !consent.consent_id) throw new Error("CONSENT_REQUIRED");
      return consent;
    }),
    validate: fromPromise(async ({ input }: { input: File }) => {
      if (!ALLOWED_TYPES.includes(input.type)) throw new Error("UPLOAD_INVALID_TYPE");
      if (input.size > MAX_BYTES) throw new Error("UPLOAD_TOO_LARGE");
      return { hash: await sha256(input), pages: await pageCount(input) };
    }),
    quote: fromPromise(async ({ input }: { input: { file: File; consentId: string; pageCount: number } }) => api.ingestQuote({ mime_type: input.file.type, size_bytes: input.file.size, page_count: input.pageCount, analysis_consent_id: input.consentId })),
    upload: fromPromise(async ({ input }: { input: { file: File; quoteId: string; consentId: string } }) => {
      const form = new FormData();
      form.set("file", input.file);
      form.set("quote_id", input.quoteId);
      if (input.consentId) form.set("analysis_consent_id", input.consentId);
      return api.ingest(form);
    }),
    poll: fromPromise(async ({ input }: { input: { jobId: string } }) => {
      for (let attempt = 0; attempt < 80; attempt += 1) {
        const job = await api.job(input.jobId);
        if (["SUCCEEDED", "COMPLETED", "FAILED"].includes(job.state)) {
          if (job.state === "FAILED") throw new ApiError(0, job.error?.code ?? "PROCESSING_FAILED", job.error?.message ?? "Document extraction failed.", { source: job.error?.source ?? "WORKER", action: job.error?.action, job_id: job.job_id, request_id: job.error?.request_id });
          return job;
        }
        await new Promise((resolve) => setTimeout(resolve, 1500));
      }
      throw new Error("Document extraction timed out.");
    }),
    submit: fromPromise(async ({ input }: { input: { fields: Record<string, string>; documentId: string; consentId: string | null } }) => {
      const money = (key: string) => rupeesToPaise(input.fields[key] ?? "");
      return api.submitOffer({
        company_legal_name: input.fields.company_legal_name,
        candidate_full_name: input.fields.candidate_full_name,
        job_title: input.fields.job_title,
        currency: input.fields.currency || "INR",
        issue_date: input.fields.issue_date,
        cin: input.fields.cin || undefined,
        website: input.fields.website || undefined,
        gstin: input.fields.gstin || undefined,
        hr_email: input.fields.hr_email || undefined,
        department: input.fields.department || undefined,
        employment_type: input.fields.employment_type || undefined,
        work_mode: input.fields.work_mode || undefined,
        ctc_paise: money("ctc_paise"), fixed_paise: money("fixed_paise"), variable_paise: money("variable_paise"),
        joining_bonus_paise: money("joining_bonus_paise"), other_components_paise: money("other_components_paise"),
        acceptance_deadline: input.fields.acceptance_deadline || undefined,
        joining_date: input.fields.joining_date || undefined,
        document_id: input.documentId,
        analysis_consent_id: input.consentId,
      });
    }),
  },
}).createMachine({
  id: "upload", initial: "idle",
  context: { ...initialContext },
  states: {
    idle: { on: { SELECT_FILE: { target: "validatingFile", actions: assign({ file: ({ event }) => event.file, mimeType: ({ event }) => event.file.type, sizeBytes: ({ event }) => event.file.size, pageCount: 0, errorCode: null, completion: null }) }, SWITCH_TO_STRUCTURED: { target: "idle", actions: assign(() => ({ ...initialContext })) }, RESET: { target: "idle", actions: assign(() => ({ ...initialContext })) } } },
    validatingFile: {
      invoke: { src: "validate", input: ({ context }) => context.file!, onDone: { guard: "withinSizeLimit", target: "consentReview", actions: assign({ sha256: ({ event }) => event.output.hash, pageCount: ({ event }) => event.output.pages, previousState: "consentReview" }) }, onError: { target: "failure", actions: assign({ error: ({ event }) => event.error, errorCode: ({ event }) => errorCode(event.error, "UPLOAD_INVALID_TYPE"), previousState: "idle", attempts: ({ context }) => context.attempts + 1 }) } },
      on: { VALIDATE_FAIL: { target: "failure", actions: assign({ errorCode: ({ event }) => event.code, previousState: "idle", attempts: ({ context }) => context.attempts + 1 }) } },
    },
    consentReview: { on: {
      GRANT_CONSENT: "creatingConsent",
      CANCEL: "idle",
      SWITCH_TO_STRUCTURED: { target: "idle", actions: assign(() => ({ ...initialContext })) },
    } },
    creatingConsent: {
      invoke: { src: "createConsent", onDone: { target: "quoting", actions: assign({ analysisConsentId: ({ event }) => event.output.consent_id, consentExpiresAt: ({ event }) => event.output.expires_at, errorCode: null, previousState: "quoteReview" }) }, onError: { target: "failure", actions: assign({ error: ({ event }) => event.error, errorCode: ({ event }) => errorCode(event.error, "CONSENT_REQUIRED"), previousState: "consentReview", attempts: ({ context }) => context.attempts + 1 }) } },
    },
    quoteReview: { on: {
      REQUEST_QUOTE: { guard: "documentAnalysisConsentGranted", target: "quoting", actions: assign({ previousState: "quoteReview" }) },
      CONFIRM_QUOTE: { guard: "quoteAvailable", target: "uploading" },
      CANCEL: "idle",
      SWITCH_TO_STRUCTURED: { target: "idle", actions: assign(() => ({ ...initialContext })) },
    } },
    quoting: {
      invoke: { src: "quote", input: ({ context }) => ({ file: context.file!, consentId: context.analysisConsentId!, pageCount: context.pageCount }), onDone: { target: "quoteReview", actions: assign({ quoteId: ({ event }) => event.output.quote_id, quoteCredits: ({ event }) => event.output.credits, previousState: "quoteReview" }) }, onError: { target: "failure", actions: assign({ error: ({ event }) => event.error, errorCode: ({ event }) => errorCode(event.error, "EXTERNAL_UNAVAILABLE"), previousState: "quoting", attempts: ({ context }) => context.attempts + 1 }) } },
    },
    uploading: {
      invoke: { src: "upload", input: ({ context }) => ({ file: context.file!, quoteId: context.quoteId!, consentId: context.analysisConsentId! }), onDone: { target: "extracting", actions: assign({ documentId: ({ event }) => event.output.document_id, jobId: ({ event }) => event.output.job_id, previousState: "uploading" }) }, onError: { target: "failure", actions: assign({ error: ({ event }) => event.error, errorCode: ({ event }) => errorCode(event.error, "UPLOAD_FAILED"), previousState: "uploading", attempts: ({ context }) => context.attempts + 1 }) } },
    },
    extracting: {
      invoke: { src: "poll", input: ({ context }) => ({ jobId: context.jobId! }), onDone: { target: "reviewingFields", actions: assign({ extractedFields: ({ event }) => reviewedFromJob(event.output.extracted_fields ?? []), confirmedFields: ({ event }) => reviewedFromJob(event.output.extracted_fields ?? []), modelUsed: ({ event }) => event.output.model_used ?? null, previousState: "reviewingFields" }) }, onError: { target: "failure", actions: assign({ error: ({ event }) => event.error, errorCode: ({ event }) => errorCode(event.error, "PROCESSING_FAILED"), previousState: "extracting", attempts: ({ context }) => context.attempts + 1 }) } },
    },
    reviewingFields: { on: {
      FIELD_CONFIRMED: { actions: assign({ confirmedFields: ({ context, event }) => ({ ...context.confirmedFields, [event.field]: event.value }) }) },
      FIELD_CLEARED: { actions: assign({ confirmedFields: ({ context, event }) => ({ ...context.confirmedFields, [event.field]: "" }) }) },
      SUBMIT: { guard: "allRequiredFieldsReviewed", target: "submitting" },
      SWITCH_TO_STRUCTURED: { target: "idle", actions: assign(() => ({ ...initialContext })) },
    } },
    submitting: { invoke: { src: "submit", input: ({ context }) => ({ fields: context.confirmedFields, documentId: context.documentId!, consentId: context.analysisConsentId! }), onDone: { target: "success", actions: assign({ resultOfferId: ({ event }) => event.output.offer_id, completion: "reviewed", errorCode: null, ...clearSensitive }) }, onError: { target: "failure", actions: assign({ error: ({ event }) => event.error, errorCode: ({ event }) => errorCode(event.error, "SUBMIT_FAILED"), attempts: ({ context }) => context.attempts + 1, previousState: "reviewingFields" }) } } },
    success: { on: { RESET: { target: "idle", actions: assign(() => ({ ...initialContext })) } } },
    failure: { on: {
      RETRY: [
        { guard: "retryConsent", target: "consentReview", actions: assign({ errorCode: null, error: null }) },
        { guard: "retryQuote", target: "quoting", actions: assign({ errorCode: null, error: null }) },
        { guard: "retryUpload", target: "uploading", actions: assign({ errorCode: null, error: null }) },
        { guard: "retryExtract", target: "extracting", actions: assign({ errorCode: null, error: null }) },
        { guard: "retryReview", target: "reviewingFields", actions: assign({ errorCode: null, error: null }) },
        { guard: "retryIdle", target: "idle", actions: assign({ errorCode: null, error: null }) },
      ],
      SWITCH_TO_STRUCTURED: { target: "idle", actions: assign(() => ({ ...initialContext })) },
      RESET: { target: "idle", actions: assign(() => ({ ...initialContext })) },
    } },
  },
});
