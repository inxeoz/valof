import { useEffect, useRef, useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { useMachine } from "@xstate/react";
import { uploadMachine } from "../machines/upload.machine";
import { useAuth } from "../auth/useAuth";
import { Button, ErrorNotice, Field, Input, Loading, Notice, PageHead, Select, StatusBadge } from "../components/ui";
import { fieldLabel, formatDateTime, rupeesToPaise } from "../lib/format";
import type { StructuredOffer } from "../api/types";

const DRAFT_KEY = "offertrust-offer-draft";

const empty = { company_legal_name: "", cin: "", website: "", gstin: "", hr_email: "", candidate_full_name: "", job_title: "", department: "", employment_type: "FULL_TIME", work_mode: "ON_SITE", currency: "INR", ctc: "", fixed: "", variable: "", bonus: "", other: "", issue_date: "", acceptance_deadline: "", joining_date: "" };

function draftFromForm(form: typeof empty): StructuredOffer {
  const optional = (value: string) => value.trim() ? value : undefined;
  return {
    company_legal_name: form.company_legal_name,
    candidate_full_name: form.candidate_full_name,
    job_title: form.job_title,
    currency: form.currency,
    issue_date: form.issue_date,
    cin: optional(form.cin),
    website: optional(form.website),
    gstin: optional(form.gstin),
    hr_email: optional(form.hr_email),
    department: optional(form.department),
    employment_type: form.employment_type,
    work_mode: form.work_mode,
    acceptance_deadline: optional(form.acceptance_deadline),
    joining_date: optional(form.joining_date),
    ctc_paise: rupeesToPaise(form.ctc),
    fixed_paise: rupeesToPaise(form.fixed),
    variable_paise: rupeesToPaise(form.variable),
    joining_bonus_paise: rupeesToPaise(form.bonus),
    other_components_paise: rupeesToPaise(form.other),
  };
}
const editableFields = ["company_legal_name", "candidate_full_name", "job_title", "currency", "issue_date", "cin", "website", "gstin", "hr_email", "department", "employment_type", "work_mode", "acceptance_deadline", "joining_date", "ctc_paise", "fixed_paise", "variable_paise", "joining_bonus_paise", "other_components_paise"] as const;

export function OfferFormPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [tab, setTab] = useState<"structured" | "upload">(params.get("tab") === "upload" ? "upload" : "structured");
  const [form, setForm] = useState({ ...empty, candidate_full_name: user?.full_name ?? "" });
  const queryClient = useQueryClient();
  const completedOfferId = useRef<string | null>(null);
  const [machine, send] = useMachine(uploadMachine);
  const set = (key: keyof typeof empty, value: string) => setForm((current) => ({ ...current, [key]: value }));
  function switchToStructured() {
    setTab("structured");
    send({ type: "SWITCH_TO_STRUCTURED" });
  }

  function review(event: FormEvent) {
    event.preventDefault();
    sessionStorage.setItem(DRAFT_KEY, JSON.stringify(draftFromForm(form)));
    navigate("/candidate/offers/new/review");
  }

  const s = machine.context;
  const machineStatus = machine.value.toString();

  useEffect(() => {
    if (!machine.matches("success")) return;
    if (s.completion === "reviewed" && s.resultOfferId && completedOfferId.current !== s.resultOfferId) {
      completedOfferId.current = s.resultOfferId;
      sessionStorage.removeItem(DRAFT_KEY);
      void queryClient.invalidateQueries({ queryKey: ["offers"] });
      navigate(`/candidate/offers/${s.resultOfferId}`, { replace: true });
    }
  }, [machine, navigate, queryClient, s.completion, s.resultOfferId, send]);
  return <><PageHead title="Submit offer" description="Enter details first. Upload only if you want document ingestion." /><div className="tabs" role="tablist" aria-label="Submission path"><button id="submit-tab-structured" role="tab" aria-selected={tab === "structured"} aria-controls="submission-panel" className={tab === "structured" ? "active" : ""} onClick={() => setTab("structured")}>Enter details</button><button id="submit-tab-upload" role="tab" aria-selected={tab === "upload"} aria-controls="submission-panel" className={tab === "upload" ? "active" : ""} onClick={() => { setTab("upload"); send({ type: "RESET" }); }}>Upload document</button></div><div id="submission-panel" role="tabpanel" aria-labelledby={tab === "structured" ? "submit-tab-structured" : "submit-tab-upload"}>{tab === "structured" ? <form onSubmit={review}><section className="panel"><h2>Company</h2><div className="field-grid"><Field label="Legal name" required><Input required value={form.company_legal_name} onChange={(e) => set("company_legal_name", e.target.value)} /></Field><Field label="CIN"><Input value={form.cin} onChange={(e) => set("cin", e.target.value)} /></Field><Field label="Website"><Input value={form.website} onChange={(e) => set("website", e.target.value)} /></Field><Field label="GSTIN"><Input value={form.gstin} onChange={(e) => set("gstin", e.target.value)} /></Field><Field label="HR email"><Input type="email" value={form.hr_email} onChange={(e) => set("hr_email", e.target.value)} /></Field></div></section><section className="panel"><h2>Role</h2><div className="field-grid"><Field label="Job title" required><Input required value={form.job_title} onChange={(e) => set("job_title", e.target.value)} /></Field><Field label="Department"><Input value={form.department} onChange={(e) => set("department", e.target.value)} /></Field><Field label="Employment type"><Select value={form.employment_type} onChange={(e) => set("employment_type", e.target.value)}><option>FULL_TIME</option><option>PART_TIME</option><option>CONTRACT</option><option>INTERNSHIP</option></Select></Field><Field label="Work mode"><Select value={form.work_mode} onChange={(e) => set("work_mode", e.target.value)}><option>ON_SITE</option><option>HYBRID</option><option>REMOTE</option></Select></Field></div></section><section className="panel"><h2>Compensation</h2><div className="field-grid"><Field label="Currency" required><Select value={form.currency} onChange={(e) => set("currency", e.target.value)}><option>INR</option></Select></Field><Field label="CTC per year (INR)"><Input inputMode="decimal" value={form.ctc} onChange={(e) => set("ctc", e.target.value)} /></Field><Field label="Fixed pay per year (INR)"><Input inputMode="decimal" value={form.fixed} onChange={(e) => set("fixed", e.target.value)} /></Field><Field label="Variable pay per year (INR)"><Input inputMode="decimal" value={form.variable} onChange={(e) => set("variable", e.target.value)} /></Field><Field label="Joining bonus (INR)"><Input inputMode="decimal" value={form.bonus} onChange={(e) => set("bonus", e.target.value)} /></Field><Field label="Other components (INR)"><Input inputMode="decimal" value={form.other} onChange={(e) => set("other", e.target.value)} /></Field></div></section><section className="panel"><h2>Dates</h2><div className="field-grid"><Field label="Issue date" required><Input type="date" required value={form.issue_date} onChange={(e) => set("issue_date", e.target.value)} /></Field><Field label="Acceptance deadline"><Input type="date" value={form.acceptance_deadline} onChange={(e) => set("acceptance_deadline", e.target.value)} /></Field><Field label="Joining date"><Input type="date" value={form.joining_date} onChange={(e) => set("joining_date", e.target.value)} /></Field></div></section><div className="actions sticky-actions"><Button type="button" onClick={() => navigate("/candidate/offers")}>Cancel</Button><Button type="submit" variant="primary">Review submission</Button></div></form> : <section className="panel"><div className="summary-strip"><StatusBadge value={machineStatus.toUpperCase()} /></div>{machine.matches("idle") && <><Notice>Choose a document to upload. You will be asked to allow document analysis before ADAPI receives the file. The credit cost is shown before extraction.</Notice><Field label="Offer document" required full hint="PDF, PNG or JPEG. Maximum 10 MB."><Input type="file" accept="application/pdf,image/png,image/jpeg" onChange={(e) => { const file = e.target.files?.[0]; if (file) send({ type: "SELECT_FILE", file }); }} /></Field></>}
{machine.matches("consentReview") && <><h2>Allow document analysis</h2><p className="muted">OfferTrust will send this document to ADAPI to read offer fields. No document is sent until you approve.</p><ul className="muted"><li>Purpose: document analysis only</li><li>Fields: company, role, compensation and dates shown in the document</li><li>Expiry: one hour after approval</li></ul><div className="actions"><Button variant="primary" onClick={() => send({ type: "GRANT_CONSENT" })}>Allow document analysis</Button><Button onClick={() => send({ type: "CANCEL" })}>Cancel</Button></div></>}{["validatingFile", "creatingConsent", "quoting", "uploading", "extracting"].includes(machineStatus) && <Loading label={machineStatus === "extracting" ? "Extracting document fields" : machineStatus === "quoting" ? "Requesting ADAPI quote" : machineStatus === "creatingConsent" ? "Creating document analysis Consent" : "Processing document"} />}{machine.matches("quoteReview") && s.quoteId && <><Notice>Document analysis Consent is active until {formatDateTime(s.consentExpiresAt)}. ADAPI quote: {s.quoteCredits} credits. Extraction starts only after you confirm.</Notice><div className="actions"><Button onClick={() => send({ type: "REQUEST_QUOTE" })}>Refresh quote</Button><Button variant="primary" disabled={!s.quoteId || s.quoteCredits <= 0} onClick={() => send({ type: "CONFIRM_QUOTE" })}>Confirm cost and upload</Button><Button onClick={() => send({ type: "RESET" })}>Cancel</Button></div></>}{machine.matches("reviewingFields") && <><h2>Review extracted fields</h2><p className="muted">No extracted value is submitted until you review it. Missing fields stay Not available.</p><div className="field-grid">{editableFields.map((field) => <Field key={field} label={fieldLabel(field)} required={["company_legal_name", "candidate_full_name", "job_title", "currency", "issue_date"].includes(field)} hint={field.endsWith("_paise") ? "Rupees" : undefined}><Input value={s.confirmedFields[field] ?? ""} onChange={(e) => send({ type: "FIELD_CONFIRMED", field, value: e.target.value })} /></Field>)}</div><div className="actions"><Button onClick={switchToStructured}>Use structured entry</Button><Button variant="primary" onClick={() => send({ type: "SUBMIT" })}>Submit reviewed offer</Button></div></>}{machine.matches("failure") && <><ErrorNotice error={s.error} fallback="Document processing failed." /><div className="actions"><Button disabled={s.attempts >= 2} onClick={() => send({ type: "RETRY" })}>Retry</Button><Button onClick={switchToStructured}>Use structured entry</Button></div></>}{machine.matches("success") && s.completion === "reviewed" && <Notice tone="success">Offer submitted from the reviewed document. Opening its verification record…<Button onClick={() => navigate(`/candidate/offers/${s.resultOfferId}`)}>View offer</Button></Notice>}</section>}</div></>;
}
