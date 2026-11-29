import { assign, fromPromise, setup } from "xstate";
import { api } from "../api/endpoints";
import { errorCode } from "../lib/errors";

export interface ConsentContext {
  consentId: string;
  requestedFields: string[];
  selectedFields: string[];
  decision: "APPROVED" | "DENIED" | "REVOKED" | null;
  reason: string;
  errorCode: string | null;
  error?: unknown;
  expiresAt: string;
  entered?: boolean;
}

export const consentMachine = setup({
  types: {
    context: {} as ConsentContext,
    input: {} as ConsentContext,
    events: {} as
      | { type: "TOGGLE_FIELD"; field: string }
      | { type: "APPROVE" }
      | { type: "DENY" }
      | { type: "REVOKE"; reason: string }
      | { type: "RETRY" }
      | { type: "CLOSE" },
  },
  guards: {
    atLeastOneFieldSelected: ({ context }) => context.selectedFields.length > 0,
    notExpired: ({ context }) => new Date(context.expiresAt).getTime() > Date.now(),
  },
  actors: {
    decide: fromPromise(async ({ input }: { input: { id: string; decision: "APPROVED" | "DENIED"; fields: string[]; reason?: string } }) => api.consentDecision(input.id, input.decision, input.fields, input.reason)),
    revoke: fromPromise(async ({ input }: { input: { id: string; reason: string } }) => api.revokeConsent(input.id, input.reason)),
  },
}).createMachine({
  id: "consent",
  initial: "awaitingDecision",
  context: ({ input }) => input,
  always: [
    { guard: ({ context }) => !context.entered && context.decision === "APPROVED", target: ".approved", actions: assign({ entered: true }) },
    { guard: ({ context }) => !context.entered && context.decision === "DENIED", target: ".denied", actions: assign({ entered: true }) },
    { guard: ({ context }) => !context.entered && context.decision === "REVOKED", target: ".revoked", actions: assign({ entered: true }) },
  ],
  states: {
    awaitingDecision: {
      entry: assign({ entered: ({ context }) => context.decision === null ? true : context.entered }),
      on: {
        TOGGLE_FIELD: { actions: assign({ selectedFields: ({ context, event }) => context.requestedFields.includes(event.field) ? context.selectedFields.includes(event.field) ? context.selectedFields.filter((f) => f !== event.field) : [...context.selectedFields, event.field] : context.selectedFields }) },
        APPROVE: { guard: ({ context }) => context.selectedFields.length > 0 && new Date(context.expiresAt).getTime() > Date.now(), target: "approving" },
        DENY: "denying",
      },
    },
    approving: {
      invoke: { src: "decide", input: ({ context }) => ({ id: context.consentId, decision: "APPROVED" as const, fields: context.selectedFields }), onDone: { target: "approved", actions: assign({ decision: "APPROVED", errorCode: null, error: null }) }, onError: { target: "failure", actions: assign({ error: ({ event }) => event.error, errorCode: ({ event }) => errorCode(event.error, "DECISION_FAILED") }) } },
    },
    denying: {
      invoke: { src: "decide", input: ({ context }) => ({ id: context.consentId, decision: "DENIED" as const, fields: [] }), onDone: { target: "denied", actions: assign({ decision: "DENIED", errorCode: null, error: null }) }, onError: { target: "failure", actions: assign({ error: ({ event }) => event.error, errorCode: ({ event }) => errorCode(event.error, "DECISION_FAILED") }) } },
    },
    approved: { on: { REVOKE: { guard: ({ context }) => context.decision === "APPROVED" && new Date(context.expiresAt).getTime() > Date.now(), target: "revoking", actions: assign({ reason: ({ event }) => event.reason }) }, CLOSE: "done" } },
    denied: { on: { CLOSE: "done" } },
    revoking: {
      invoke: { src: "revoke", input: ({ context }) => ({ id: context.consentId, reason: context.reason }), onDone: { target: "revoked", actions: assign({ decision: "REVOKED" }) }, onError: { target: "failure", actions: assign({ error: ({ event }) => event.error, errorCode: ({ event }) => errorCode(event.error, "REVOKE_FAILED") }) } },
    },
    revoked: { on: { CLOSE: "done" } },
    failure: { on: { RETRY: [
      { guard: ({ context }) => context.decision === "APPROVED", target: "approved", actions: assign({ error: null, errorCode: null }) },
      { target: "awaitingDecision", actions: assign({ error: null, errorCode: null }) },
    ], CLOSE: "done" } },
    done: { type: "final" },
  },
});
