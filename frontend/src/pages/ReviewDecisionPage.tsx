import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/endpoints";
import { Button, ErrorNotice, ErrorState, Field, Loading, Notice, PageHead, Select, StatusBadge, Textarea } from "../components/ui";

export function ReviewDecisionPage() {
  const { id = "" } = useParams();
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: ["reviews"], queryFn: () => api.reviews() });
  const item = query.data?.items.find((row) => row.id === id);
  const [decision, setDecision] = useState("CLEAR_REVIEW_FLAG");
  const [reason, setReason] = useState("");
  const mutation = useMutation({ mutationFn: () => api.reviewDecision(id, decision, reason), onSuccess: () => { void queryClient.invalidateQueries({ queryKey: ["reviews"] }); } });
  if (query.isLoading) return <Loading label="Loading Review Flag" />;
  if (query.error) return <ErrorState error={query.error} retry={() => void query.refetch()} />;
  if (!item) return <ErrorState error={new Error("Review Flag not found.")} />;
  return <><PageHead title="Review Flag decision" description={item.offer_trust_id || item.offer_id || id} /><div className="summary-strip"><StatusBadge value={item.state} /></div><section className="panel"><h2>Reason and Evidence</h2><dl className="kv"><div className="kv-row"><dt>Reason code</dt><dd>{item.reason_code}</dd></div><div className="kv-row"><dt>Explanation</dt><dd>{item.reason || "Not available"}</dd></div><div className="kv-row"><dt>Evidence summary</dt><dd>{item.evidence_summary || "Not available"}</dd></div><div className="kv-row"><dt>Authenticity</dt><dd><StatusBadge value={item.authenticity_status} /></dd></div></dl>{item.offer_id && <Link className="btn" to={`/reviewer/offers/${item.offer_id}`}>View original Offer and Evidence</Link>}</section><section className="panel"><h2>Record decision</h2><Field label="Decision"><Select value={decision} onChange={(e) => setDecision(e.target.value)}><option value="CLEAR_REVIEW_FLAG">Clear Review Flag</option><option value="REJECT_OFFER">Reject offer</option><option value="ESCALATE_TO_FRAUD_CASE">Escalate to fraud case</option></Select></Field><Field label="Reason" required><Textarea required minLength={20} value={reason} onChange={(e) => setReason(e.target.value)} /></Field><Notice>Rejecting an Offer is the only Review decision that sets authenticity to REJECTED.</Notice>{mutation.error ? <ErrorNotice error={mutation.error} fallback="The decision could not be recorded." /> : null}{mutation.isSuccess && <Notice tone="success">Decision recorded.</Notice>}<Button variant="primary" disabled={reason.trim().length < 20 || mutation.isPending} onClick={() => mutation.mutate()}>Record decision</Button></section></>;
}
