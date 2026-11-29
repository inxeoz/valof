import { assign, fromPromise, setup } from "xstate";
import { api } from "../api/endpoints";
import { errorCode } from "../lib/errors";

export interface VerificationContext {
  offerId: string;
  companyId: string | null;
  requestedFields: string[];
  purpose: string;
  consentId: string | null;
  recipientEmail: string;
  requestId: string | null;
  expiresAt: string | null;
  responseState: string | null;
  reason: string;
  errorCode: string | null;
  error?: unknown;
}

export const verificationRequestMachine = setup({
  types: {
    context: {} as VerificationContext,
    input: {} as VerificationContext,
    events: {} as { type: "OPEN"; consentId: string; companyId: string | null; recipientEmail: string; requestedFields: string[]; purpose: string } | { type: "CONSENT_PRESENT"; consentId: string } | { type: "CREATE_OK"; requestId: string; expiresAt: string } | { type: "CREATE_FAILED"; code: string } | { type: "RESPONSE"; state: string } | { type: "CLOSE" } | { type: "RETRY" } | { type: "CANCEL" },
  },
  guards: { hasCompanyContactConsent: ({ context }) => !!context.consentId, fieldsSubsetOfConsent: ({ context }) => context.requestedFields.length > 0, companyResolved: ({ context }) => !!context.companyId || !!context.recipientEmail.trim(), requestNotExpired: ({ context }) => !context.expiresAt || new Date(context.expiresAt).getTime() > Date.now() },
  actors: { create: fromPromise(async ({ input }: { input: VerificationContext }) => api.requestVerification(input.offerId, { consent_id: input.consentId!, company_id: input.companyId, recipient_email: input.recipientEmail || undefined, requested_fields: input.requestedFields, purpose: input.purpose })) },
}).createMachine({
  id: "verificationRequest", initial: "idle", context: ({ input }) => input,
  states: {
    idle: { on: { OPEN: { target: "checkingConsent", actions: assign({ consentId: ({ event }) => event.consentId, companyId: ({ event }) => event.companyId, recipientEmail: ({ event }) => event.recipientEmail, requestedFields: ({ event }) => event.requestedFields, purpose: ({ event }) => event.purpose }) } } },
    checkingConsent: { always: [{ guard: "hasCompanyContactConsent", target: "creating" }, { target: "awaitingConsent" }] },
    awaitingConsent: { on: { CONSENT_PRESENT: { guard: "fieldsSubsetOfConsent", target: "creating", actions: assign({ consentId: ({ event }) => event.consentId }) }, CANCEL: "done" } },
    creating: { invoke: { src: "create", input: ({ context }) => context, onDone: { target: "awaitingResponse", actions: assign({ requestId: ({ event }) => event.output.request_id, expiresAt: ({ event }) => event.output.expires_at, responseState: ({ event }) => event.output.state, error: null, errorCode: null }) }, onError: { target: "failure", actions: assign({ error: ({ event }) => event.error, errorCode: ({ event }) => errorCode(event.error, "CREATE_FAILED") }) } } },
    awaitingResponse: { on: { RESPONSE: [{ guard: ({ event }) => event.state === "CONFIRMED", target: "confirmed", actions: assign({ responseState: ({ event }) => event.state }) }, { guard: ({ event }) => event.state === "PARTIALLY_CONFIRMED", target: "partiallyConfirmed", actions: assign({ responseState: ({ event }) => event.state }) }, { guard: ({ event }) => event.state === "DENIED", target: "deniedReview", actions: assign({ responseState: ({ event }) => event.state }) }, { guard: ({ event }) => event.state === "EXPIRED", target: "expired", actions: assign({ responseState: ({ event }) => event.state }) }] } },
    partiallyConfirmed: { on: { CLOSE: "done" } }, confirmed: { on: { CLOSE: "done" } }, deniedReview: { on: { CLOSE: "done" } }, expired: { on: { CLOSE: "done" } },
    failure: { on: { RETRY: { target: "creating", actions: assign({ error: null, errorCode: null }) }, CANCEL: "done" } }, done: { type: "final" },
  },
});
