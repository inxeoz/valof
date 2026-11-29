import { useMachine } from "@xstate/react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/endpoints";
import type { Consent } from "../api/types";
import { consentMachine } from "../machines/consent.machine";
import { Button, ErrorNotice, ErrorState, KeyValues, Loading, Notice, PageHead, StatusBadge } from "../components/ui";
import { fieldLabel, formatDate } from "../lib/format";

export function ConsentDetailPage() {
  const { id = "" } = useParams();
  const query = useQuery({ queryKey: ["consent", id], queryFn: () => api.consent(id) });
  if (query.isLoading) return <Loading label="Loading Consent request" />;
  if (query.error) return <ErrorState error={query.error} retry={() => void query.refetch()} />;
  return query.data ? <ConsentDecision consent={query.data} /> : null;
}

function ConsentDecision({ consent }: { consent: Consent }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [machine, send] = useMachine(consentMachine, { input: { consentId: consent.consent_id, requestedFields: consent.requested_fields, selectedFields: consent.state === "APPROVED" ? consent.approved_fields ?? [] : [], expiresAt: consent.expires_at, decision: consent.state as "APPROVED" | "DENIED" | "REVOKED", reason: consent.reason ?? "", errorCode: null } });
  const s = machine.context;
  return <><PageHead title={`${consent.company_name} · Consent request`} description={`${consent.requester_name} requests ${consent.purpose.replaceAll("_", " ").toLowerCase()}.`} /><div className="summary-strip"><StatusBadge value={machine.value.toString().toUpperCase()} /></div><section className="panel"><KeyValues rows={[["Request ID", consent.consent_id], ["Requester", consent.requester_name], ["Company", consent.company_name], ["Purpose", consent.purpose.replaceAll("_", " ")], ["Expires", formatDate(consent.expires_at)]]} /></section>{machine.matches("awaitingDecision") && <><section className="panel"><h2>Select fields to share</h2><p id="consent-field-note" className="muted">Compensation is never selected by default.</p>{consent.requested_fields.map((field) => <label className="check-row" key={field}><input type="checkbox" checked={s.selectedFields.includes(field)} onChange={() => send({ type: "TOGGLE_FIELD", field })} /><span>{fieldLabel(field)}</span></label>)}</section><div className="actions sticky-actions"><Button variant="danger" onClick={() => send({ type: "DENY" })}>Deny request</Button><Button variant="primary" disabled={!s.selectedFields.length} aria-describedby="consent-field-note" onClick={() => send({ type: "APPROVE" })}>Approve selected fields</Button></div></>}{machine.matches("approved") && <><Notice tone="success">Approved fields: {s.selectedFields.map(fieldLabel).join(", ")}. Sharing stops after {formatDate(s.expiresAt)}.</Notice><div className="actions"><Button variant="danger" onClick={() => send({ type: "REVOKE", reason: "Candidate revoked sharing." })}>Revoke future sharing</Button><Button onClick={() => { void queryClient.invalidateQueries({ queryKey: ["consents"] }); navigate("/candidate/consents"); }}>Back to inbox</Button></div></>}{machine.matches("denied") && <Notice tone="success">Request denied. No requested fields were disclosed.<Button onClick={() => navigate("/candidate/consents")}>Back to inbox</Button></Notice>}{machine.matches("revoking") && <Loading label="Revoking Consent" />}{machine.matches("revoked") && <Notice tone="success">Future disclosure stopped. Past disclosure remains in the Audit Log.<Button onClick={() => navigate("/candidate/consents")}>Back to inbox</Button></Notice>}{machine.matches("failure") && <><ErrorNotice error={s.error} fallback="The Consent decision could not be saved." /><div className="actions"><Button onClick={() => send({ type: "RETRY" })}>Try again</Button><Link className="btn" to="/candidate/consents">Back to inbox</Link></div></>}{machine.matches("denying") && <Loading label="Recording denial" />}{machine.matches("approving") && <Loading label="Recording approval" />}</>;
}
