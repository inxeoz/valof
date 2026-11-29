import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "../api/endpoints";
import { ApiError } from "../api/client";
import type { StructuredOffer } from "../api/types";
import { Button, ErrorNotice, ErrorState, KeyValues, Notice, PageHead } from "../components/ui";
import { fieldLabel, formatDate, money } from "../lib/format";

export function ReviewSubmissionPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const raw = sessionStorage.getItem("offertrust-offer-draft");
  let draft: StructuredOffer | null = null;
  let draftError: ApiError | null = null;
  try {
    draft = raw ? JSON.parse(raw) as StructuredOffer : null;
  } catch {
    draftError = new ApiError(0, "DRAFT_INVALID", "The saved offer draft is invalid. Enter the details again before submitting.");
  }
  const submission = draft ? Object.fromEntries(Object.entries(draft).map(([key, value]) => [key, typeof value === "string" && value.trim() === "" ? undefined : value])) as StructuredOffer : null;
  const mutation = useMutation({ mutationFn: (value: StructuredOffer) => api.submitOffer(value), onSuccess: (result) => { sessionStorage.removeItem("offertrust-offer-draft"); void queryClient.invalidateQueries({ queryKey: ["offers"] }); navigate(`/candidate/offers/${result.offer_id}`, { replace: true }); } });
  if (draftError) return <><PageHead title="Review submission" /><ErrorState title="The saved draft could not be loaded" error={draftError} retry={() => navigate("/candidate/offers/new")} /></>;
  if (!draft || !submission) return <><PageHead title="Review submission" /><EmptySubmission /></>;
  const fields: [string, string | number | undefined][] = [["company_legal_name", draft.company_legal_name], ["candidate_full_name", draft.candidate_full_name], ["job_title", draft.job_title], ["cin", draft.cin], ["website", draft.website], ["gstin", draft.gstin], ["hr_email", draft.hr_email], ["department", draft.department], ["employment_type", draft.employment_type], ["work_mode", draft.work_mode], ["ctc_paise", draft.ctc_paise], ["fixed_paise", draft.fixed_paise], ["variable_paise", draft.variable_paise], ["joining_bonus_paise", draft.joining_bonus_paise], ["other_components_paise", draft.other_components_paise], ["issue_date", draft.issue_date], ["acceptance_deadline", draft.acceptance_deadline], ["joining_date", draft.joining_date]];
  return <><PageHead title="Review submission" description="Check the exact values that will be submitted for verification." />{mutation.error ? <ErrorNotice id="submission-error" error={mutation.error} fallback="The offer could not be submitted. Your saved draft is still available." /> : null}<section className="panel"><KeyValues rows={fields.map(([key, value]) => [fieldLabel(key), key.endsWith("_paise") ? money(value as number | undefined, draft.currency) : key.endsWith("date") || key === "acceptance_deadline" ? formatDate(value as string | undefined) : value ?? "Not available"])} /></section><Notice>Submitting creates an OfferTrust record. It does not prove that the company issued the offer.</Notice><div className="actions sticky-actions"><Button onClick={() => navigate("/candidate/offers/new")}>Edit details</Button><Button variant="primary" disabled={mutation.isPending} aria-describedby={mutation.error ? "submission-error" : undefined} onClick={() => mutation.mutate(submission)}>{mutation.isPending ? "Submitting…" : mutation.error ? "Retry submission" : "Submit offer"}</Button></div></>;
}

function EmptySubmission() { const navigate = useNavigate(); return <div className="empty"><h2>No draft found</h2><p>Enter the offer details before reviewing a submission.</p><Button variant="primary" onClick={() => navigate("/candidate/offers/new")}>Enter offer details</Button></div>; }
