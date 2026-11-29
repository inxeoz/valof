import { useState } from "react";
import { useParams } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "../api/endpoints";
import { Button, ErrorNotice, ErrorState, Field, Loading, Notice, PageHead, Select, StatusBadge, Textarea } from "../components/ui";

export function ReviewerCasePage() {
  const { id = "" } = useParams();
  const query = useQuery({ queryKey: ["fraud-case", id], queryFn: () => api.fraudCase(id) });
  const [decision, setDecision] = useState("SUBSTANTIATED");
  const [reason, setReason] = useState("");
  const mutation = useMutation({ mutationFn: () => api.fraudDecision(id, decision, reason), onSuccess: () => { void query.refetch(); } });
  if (query.isLoading) return <Loading label="Loading fraud case" />;
  if (query.error) return <ErrorState error={query.error} retry={() => void query.refetch()} />;
  const item = query.data;
  if (!item) return null;
  return <><PageHead title={`Fraud case ${item.id}`} description={`${item.subject_type}${item.subject_id ? ` ${item.subject_id}` : ""}`} /><div className="summary-strip"><StatusBadge value={item.state} />{item.appeal?.state && <StatusBadge value={`APPEAL ${item.appeal.state}`} />}</div><section className="panel"><h2>Finding</h2><p>{item.finding}</p><h3>Evidence IDs</h3><p className="muted">{item.evidence_ids?.join(", ") || "Not available"}</p></section>{item.appeal && <section className="panel"><h2>Appeal {item.appeal.appeal_id}</h2><StatusBadge value={item.appeal.state} /><p>{item.appeal.grounds}</p>{item.appeal.decision_reason && <p className="muted">{item.appeal.decision_reason}</p>}</section>}<section className="panel"><h2>Decision history</h2>{item.decision_history?.length ? item.decision_history.map((entry, index) => <div className="history-row" key={`${entry.decision}-${index}`}><strong>{entry.decision}</strong><p>{entry.reason}</p></div>) : <p className="muted">No decisions recorded.</p>}</section><section className="panel"><h2>Record decision</h2><Field label="Decision"><Select value={decision} onChange={(e) => setDecision(e.target.value)}><option value="SUBSTANTIATED">Substantiated</option><option value="NOT_SUBSTANTIATED">Not substantiated</option><option value="DISMISSED">Dismissed</option>{!!item.appeal && (item.state === "APPEALED" || item.state === "SUBSTANTIATED") && <><option value="UPHELD">Uphold finding</option><option value="OVERTURNED">Overturn finding</option></>}</Select></Field><Field label="Reason" required><Textarea required minLength={20} value={reason} onChange={(e) => setReason(e.target.value)} /></Field><Notice>An overturned appeal removes the active registry finding. An upheld appeal keeps it in place.</Notice>{mutation.error ? <ErrorNotice error={mutation.error} fallback="The decision could not be recorded." /> : null}{mutation.isSuccess && <Notice tone="success">Decision recorded.</Notice>}<Button variant="primary" disabled={reason.trim().length < 20 || mutation.isPending} onClick={() => mutation.mutate()}>Record decision</Button></section></>;
}
