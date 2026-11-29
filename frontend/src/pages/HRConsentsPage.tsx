import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/endpoints";
import { useAuth } from "../auth/useAuth";
import { Button, EmptyState, ErrorNotice, ErrorState, Field, Input, Loading, Notice, PageHead } from "../components/ui";
import { fieldLabel, formatDate } from "../lib/format";

export function HRConsentsPage() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [offerId, setOfferId] = useState("");
  const [fields, setFields] = useState("company_legal_name,ctc_paise");
  const [expiresAt, setExpiresAt] = useState("");
  const query = useQuery({ queryKey: ["consent-grants", user?.company_id], queryFn: () => api.consentGrants(user?.company_id ?? ""), enabled: !!user?.company_id });
  const request = useMutation({ mutationFn: () => api.requestConsent({ offer_trust_id: offerId, purpose: "COMPENSATION_SHARING", requested_fields: fields.split(",").map((field) => field.trim()).filter(Boolean), expires_at: new Date(expiresAt).toISOString() }), onSuccess: () => { setOpen(false); setOfferId(""); void queryClient.invalidateQueries({ queryKey: ["consent-grants"] }); } });
  return <><PageHead title="Consent grants" description="Request field-level access or review active Candidate grants. Hidden values are never reconstructed." actions={<Button variant="primary" aria-expanded={open} aria-controls={open ? "request-consent-panel" : undefined} onClick={() => setOpen((value) => !value)}>Request Consent</Button>} />{open && <section id="request-consent-panel" className="panel"><h2>Request Candidate Consent</h2><p className="muted">The Candidate sees the exact field list and can approve, narrow or deny it.</p><div className="field-grid"><Field label="OfferTrust ID" required full><Input value={offerId} onChange={(event) => setOfferId(event.target.value)} placeholder="OT-2026-000001" /></Field><Notice>This endpoint requests compensation sharing only.</Notice><Field label="Expires"><Input type="datetime-local" value={expiresAt} onChange={(event) => setExpiresAt(event.target.value)} /></Field><Field label="Requested fields" required full hint="Comma-separated API field names. Compensation is never assumed."><Input value={fields} onChange={(event) => setFields(event.target.value)} /></Field></div>{request.error ? <ErrorNotice error={request.error} fallback="The Consent request could not be sent." /> : null}{request.isSuccess && <Notice tone="success">Consent request {request.data.consent_id} sent to the Candidate.</Notice>}<Button variant="primary" disabled={!offerId || !fields || !expiresAt || request.isPending} onClick={() => request.mutate()}>Send request</Button></section>}{query.isLoading ? <Loading /> : query.error ? <ErrorState error={query.error} retry={() => void query.refetch()} /> : query.data?.items.length ? <div className="table-wrap"><table><thead><tr><th scope="col">Candidate</th><th scope="col">Fields</th><th scope="col">Purpose</th><th scope="col">Expires</th></tr></thead><tbody>{query.data.items.map((item) => <tr key={item.grant_id}><td data-label="Candidate">{item.candidate_name}</td><td data-label="Fields">{item.fields.map(fieldLabel).join(", ")}</td><td data-label="Purpose">{item.purpose.replaceAll("_", " ")}</td><td data-label="Expires">{formatDate(item.expires_at)}</td></tr>)}</tbody></table></div> : <EmptyState title="No active grants">Candidate-approved field grants will appear here.</EmptyState>}</>;
}
