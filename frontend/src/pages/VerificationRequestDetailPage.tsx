import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/endpoints";
import { Button, ErrorNotice, ErrorState, Field, Loading, Notice, PageHead, Select, StatusBadge, Textarea } from "../components/ui";
import { fieldLabel, formatDate } from "../lib/format";

export function VerificationRequestDetailPage() {
  const { id = "" } = useParams();
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: ["verification-request", id], queryFn: () => api.verificationRequest(id) });
  const [selected, setSelected] = useState<string[]>([]);
  const [outcome, setOutcome] = useState("PARTIALLY_CONFIRMED");
  const [reasonValue, setReasonValue] = useState("");
  const reason = reasonValue.trim();
  const reasonError = outcome === "DENIED" && reason.length < 20 ? "Give a reason of at least 20 characters." : outcome === "UNABLE_TO_VERIFY" && !reason ? "Give a reason explaining why you cannot verify the request." : undefined;
  const noFields = outcome === "PARTIALLY_CONFIRMED" && selected.length === 0;
  const mutation = useMutation({ mutationFn: () => api.respondVerification(id, outcome, outcome === "CONFIRMED" ? query.data?.requested_fields ?? [] : selected, reason), onSuccess: () => { void queryClient.invalidateQueries({ queryKey: ["verification-requests"] }); void queryClient.invalidateQueries({ queryKey: ["verification-request", id] }); } });
  if (query.isLoading) return <Loading label="Loading verification request" />;
  if (query.error) return <ErrorState error={query.error} retry={() => void query.refetch()} />;
  const item = query.data;
  if (!item) return null;
  const answered = item.state !== "AWAITING_RESPONSE";
  return <><PageHead title="Respond to verification request" description={item.offer_trust_id} /><div className="summary-strip"><StatusBadge value={item.state} /></div><section className="panel"><h2>Request details</h2><dl className="kv"><div className="kv-row"><dt>Purpose</dt><dd>{item.purpose || "Not available"}</dd></div><div className="kv-row"><dt>Expires</dt><dd>{formatDate(item.expires_at)}</dd></div><div className="kv-row"><dt>Confirmed fields</dt><dd>{item.confirmed_fields?.map(fieldLabel).join(", ") || "Not available"}</dd></div><div className="kv-row"><dt>Response reason</dt><dd>{item.response_reason || "Not available"}</dd></div></dl></section>{!answered ? <section className="panel"><h2>Confirm each field</h2><p className="muted">Compensation is present only when an active Consent grant authorizes it.</p>{item.requested_fields.map((field) => <label className="check-row" key={field}><input type="checkbox" checked={outcome === "CONFIRMED" || selected.includes(field)} disabled={outcome === "CONFIRMED"} onChange={() => setSelected((current) => current.includes(field) ? current.filter((f) => f !== field) : [...current, field])} /><span>{fieldLabel(field)}</span></label>)}<Field label="Response"><Select value={outcome} onChange={(e) => setOutcome(e.target.value)}><option value="PARTIALLY_CONFIRMED">Confirm selected fields</option><option value="CONFIRMED">Confirm every requested field</option><option value="DENIED">Deny request</option><option value="UNABLE_TO_VERIFY">Unable to verify</option></Select></Field><Field label="Reason" required={outcome === "DENIED" || outcome === "UNABLE_TO_VERIFY"} error={reasonError} hint="Denial requires at least 20 characters and creates a Review Flag. Unable to verify requires a reason."><Textarea value={reasonValue} onChange={(e) => setReasonValue(e.target.value)} /></Field>{mutation.error ? <ErrorNotice error={mutation.error} fallback="The response could not be saved." /> : null}{mutation.isSuccess && <Notice tone="success">Response recorded. Authenticity is calculated by the backend.</Notice>}<Button variant="primary" disabled={mutation.isPending || noFields || !!reasonError} onClick={() => mutation.mutate()}>Submit response</Button></section> : <Notice>This request was answered on {formatDate(item.responded_at)}.</Notice>}<Link to="/hr/verification-requests">Back to queue</Link></>;
}
