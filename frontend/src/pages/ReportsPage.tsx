import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMachine } from "@xstate/react";
import { api } from "../api/endpoints";
import { appealMachine } from "../machines/appeal.machine";
import { useAuth } from "../auth/useAuth";
import { Button, EmptyState, ErrorNotice, ErrorState, Field, Input, Loading, Notice, PageHead, StatusBadge, Textarea } from "../components/ui";
import { formatDate } from "../lib/format";

export function ReportsPage() {
  const { id } = useParams();
  const { user } = useAuth();
  const query = useQuery({ queryKey: ["reports", user?.id], queryFn: () => api.reports() });
  return <><PageHead title="Reports and appeals" description="A fraud report records an allegation. Only a reviewer can change authenticity." />{id ? <AppealForm caseId={id} /> : <section className="panel"><h2>File a report</h2><ReportForm /></section>}<section className="panel"><h2>Your reports</h2>{query.isLoading ? <Loading /> : query.error ? <ErrorState error={query.error} retry={() => void query.refetch()} /> : query.data?.items.length ? <div className="table-wrap"><table><thead><tr><th>Report</th><th>Subject</th><th>State</th><th>Filed</th></tr></thead><tbody>{query.data.items.map((item) => <tr key={item.report_id}><td>{item.report_id}<div className="row-meta">{item.offer_id ? <Link to={`/candidate/offers/${item.offer_id}`}>Offer {item.offer_id}</Link> : "No offer linked"}</div></td><td>{item.subject_type}{item.subject_id ? <div className="row-meta">{item.subject_id}</div> : null}</td><td><StatusBadge value={item.state} /></td><td>{formatDate(item.created_at)}</td></tr>)}</tbody></table></div> : <EmptyState title="No reports filed">Use Report issue on an Offer Passport when something needs reviewer attention.</EmptyState>}</section></>;
}

function ReportForm() {
  const { user } = useAuth();
  const [allegation, setAllegation] = useState("");
  const queryClient = useQueryClient();
  const mutation = useMutation({ mutationFn: () => {
    if (!user) throw new Error("A signed-in account is required.");
    return api.submitReport({ subject_type: user.role === "HR" ? "HR_USER" : "CANDIDATE", subject_id: user.id, allegation: `Self-report by the account holder. ${allegation.trim()}` });
  }, onSuccess: () => { setAllegation(""); void queryClient.invalidateQueries({ queryKey: ["reports"] }); } });
  if (!user) return <Notice>Sign in to file a report.</Notice>;
  return <form onSubmit={(e) => { e.preventDefault(); mutation.mutate(); }}><Notice>This form files a self-report about your own account. To report an offer, use Report issue on its Verification Passport.</Notice><Field label="Allegation" required full hint="State what you believe is wrong. Do not include passwords or identity documents."><Textarea required minLength={20} value={allegation} onChange={(e) => setAllegation(e.target.value)} /></Field>{mutation.error ? <ErrorNotice error={mutation.error} fallback="The report could not be filed." /> : null}{mutation.isSuccess && <Notice tone="success">Report recorded.</Notice>}<Button type="submit" variant="primary" disabled={allegation.trim().length < 20 || mutation.isPending}>Submit report</Button></form>;
}

function AppealForm({ caseId }: { caseId: string }) {
  const [evidenceInput, setEvidenceInput] = useState("");
  const [machine, send] = useMachine(appealMachine, { input: { caseId, grounds: "", evidenceIds: [], decision: null, errorCode: null } });
  const s = machine.context;
  return <section className="panel"><h2>Appeal a substantiated finding</h2>{machine.matches("draft") && <><Field label="Grounds for appeal" required full hint="At least 20 characters. Registry restrictions remain in place while the appeal is reviewed."><Textarea value={s.grounds} onChange={(e) => send({ type: "SET_GROUNDS", grounds: e.target.value })} /></Field><Field label="Supporting Evidence IDs" full hint="Comma-separated IDs from Evidence already uploaded through an authorized endpoint. Maximum 5."><Input value={evidenceInput} onChange={(e) => { setEvidenceInput(e.target.value); send({ type: "ADD_EVIDENCE", evidenceIds: e.target.value.split(",").map((id) => id.trim()).filter(Boolean) }); }} /></Field></>}{machine.matches("reviewing") && <><p>{s.grounds}</p><Notice>Supporting evidence IDs: {s.evidenceIds.length ? s.evidenceIds.join(", ") : "None attached"}. The registry is not changed automatically.</Notice><div className="actions"><Button onClick={() => send({ type: "EDIT" })}>Edit</Button><Button variant="primary" onClick={() => send({ type: "SUBMIT" })}>Submit appeal</Button></div></>}{machine.matches("submitting") && <Loading label="Submitting appeal" />}{machine.matches("submitted") && <Notice tone="success">Appeal submitted. A reviewer will reassess the finding and record a decision.</Notice>}{machine.matches("failure") && <><ErrorNotice error={s.error} fallback="The appeal could not be submitted." /><Button onClick={() => send({ type: "RETRY" })}>Try again</Button></>}{machine.matches("draft") && <div className="actions"><Button variant="primary" disabled={s.grounds.trim().length < 20} onClick={() => send({ type: "REVIEW" })}>Review appeal</Button></div>}</section>;
}
