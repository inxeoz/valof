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
    events: {} as { type: "OPEN"; consentId: string; companyId: string | null; recipientEmail: string; requestedFields: string[]; purpose: string } | { type: "RETRY" },
  },
  guards: { hasCompanyContactConsent: ({ event }) => event.type === "OPEN" && !!event.consentId },
  actors: { create: fromPromise(async ({ input }: { input: VerificationContext }) => api.requestVerification(input.offerId, { consent_id: input.consentId!, company_id: input.companyId, recipient_email: input.recipientEmail || undefined, requested_fields: input.requestedFields, purpose: input.purpose })) },
}).createMachine({
  id: "verificationRequest", initial: "idle", context: ({ input }) => input,
  states: {
    idle: { on: { OPEN: { guard: "hasCompanyContactConsent", target: "creating", actions: assign({ consentId: ({ event }) => event.consentId, companyId: ({ event }) => event.companyId, recipientEmail: ({ event }) => event.recipientEmail, requestedFields: ({ event }) => event.requestedFields, purpose: ({ event }) => event.purpose }) } } },
    creating: { invoke: { src: "create", input: ({ context }) => context, onDone: { target: "awaitingResponse", actions: assign({ requestId: ({ event }) => event.output.request_id, expiresAt: ({ event }) => event.output.expires_at, responseState: ({ event }) => event.output.state, error: null, errorCode: null }) }, onError: { target: "failure", actions: assign({ error: ({ event }) => event.error, errorCode: ({ event }) => errorCode(event.error, "CREATE_FAILED") }) } } },
    awaitingResponse: {},
    failure: { on: { RETRY: { target: "creating", actions: assign({ error: null, errorCode: null }) } } },
  },
});
