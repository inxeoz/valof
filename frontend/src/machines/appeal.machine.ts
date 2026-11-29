import { assign, fromPromise, setup } from "xstate";
import { api } from "../api/endpoints";
import { errorCode } from "../lib/errors";

export interface AppealContext {
  caseId: string;
  grounds: string;
  evidenceIds: string[];
  decision: string | null;
  errorCode: string | null;
  error?: unknown;
}

export const appealMachine = setup({
  types: { context: {} as AppealContext, input: {} as AppealContext, events: {} as { type: "SET_GROUNDS"; grounds: string } | { type: "ADD_EVIDENCE"; evidenceIds: string[] } | { type: "REVIEW" } | { type: "EDIT" } | { type: "SUBMIT" } | { type: "CANCEL" } | { type: "RETRY" } | { type: "CLOSE" } },
  guards: { groundsMinLength: ({ context }) => context.grounds.trim().length >= 20, evidenceWithinLimit: ({ context }) => context.evidenceIds.length <= 5 },
  actors: { submit: fromPromise(async ({ input }: { input: AppealContext }) => api.appeal(input.caseId, input.grounds, input.evidenceIds)) },
}).createMachine({
  id: "appeal", initial: "draft", context: ({ input }) => input,
  states: {
    draft: { on: { SET_GROUNDS: { actions: assign({ grounds: ({ event }) => event.grounds }) }, ADD_EVIDENCE: { guard: ({ event }) => event.evidenceIds.length <= 5, actions: assign({ evidenceIds: ({ event }) => [...new Set(event.evidenceIds)] }) }, REVIEW: { guard: "groundsMinLength", target: "reviewing" } } },
    reviewing: { on: { EDIT: "draft", SUBMIT: { guard: ({ context }) => context.grounds.trim().length >= 20 && context.evidenceIds.length <= 5, target: "submitting" }, CANCEL: "done" } },
    submitting: { invoke: { src: "submit", input: ({ context }) => context, onDone: { target: "submitted", actions: assign({ error: null, errorCode: null }) }, onError: { target: "failure", actions: assign({ error: ({ event }) => event.error, errorCode: ({ event }) => errorCode(event.error, "SUBMIT_FAILED") }) } } },
    submitted: { on: { CLOSE: "done" } },
    failure: { on: { RETRY: { target: "submitting", actions: assign({ error: null, errorCode: null }) }, EDIT: "draft", CLOSE: "done" } },
    done: { type: "final" },
  },
});
