import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import { OfferFormPage } from "./OfferFormPage";

vi.mock("../api/endpoints", () => ({ api: {
  ingestQuote: vi.fn(), ingest: vi.fn(), job: vi.fn(), submitOffer: vi.fn(),
} }));
vi.mock("../api/documentAnalysis", () => ({ createDocumentAnalysisConsent: vi.fn() }));
vi.mock("../auth/useAuth", () => ({ useAuth: () => ({ user: { role: "CANDIDATE", full_name: "Asha R." } }) }));
import { api } from "../api/endpoints";
import { createDocumentAnalysisConsent } from "../api/documentAnalysis";

const uploadApi = vi.mocked(api);
const consentApi = vi.mocked(createDocumentAnalysisConsent);

function LocationProbe() {
  const location = useLocation();
  return <span data-testid="location">{location.pathname}</span>;
}

function renderPage() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<MemoryRouter initialEntries={["/candidate/offers/new?tab=upload"]}><QueryClientProvider client={queryClient}><OfferFormPage /><LocationProbe /></QueryClientProvider></MemoryRouter>);
}

function renderStructuredPage() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<MemoryRouter initialEntries={["/candidate/offers/new"]}><QueryClientProvider client={queryClient}><OfferFormPage /><LocationProbe /></QueryClientProvider></MemoryRouter>);
}

function chooseFile() {
  fireEvent.change(screen.getByLabelText("Offer document"), { target: { files: [new File(["offer"], "offer.png", { type: "image/png" })] } });
}

describe("OfferFormPage document path", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    sessionStorage.clear();
    vi.stubGlobal("crypto", { subtle: { digest: vi.fn().mockResolvedValue(new ArrayBuffer(32)) } });
    consentApi.mockResolvedValue({ consent_id: "consent-1", id: "row-1", state: "APPROVED", expires_at: "2099-01-01T01:00:00Z" });
    uploadApi.ingestQuote.mockResolvedValue({ quote_id: "quote-1", estimated_pages: 1, credits: 2, currency: "ADAPI_CREDITS", expires_at: "2099-01-01T00:00:00Z" });
    uploadApi.ingest.mockResolvedValue({ document_id: "doc-1", quote_id: "quote-1", quote_credits: 2, offer_id: null, job_id: "job-1", processing_status: "QUEUED" });
    uploadApi.job.mockResolvedValue({ job_id: "job-1", job_type: "INGEST", state: "COMPLETED", attempts: 1, max_attempts: 3, extracted_fields: [
      { field_name: "company_legal_name", value_text: "Acme Technologies" },
      { field_name: "candidate_full_name", value_text: "Asha R." },
      { field_name: "job_title", value_text: "Software Engineer" },
      { field_name: "currency", value_text: "INR" },
      { field_name: "issue_date", value_text: "2026-11-29" },
      { field_name: "ctc_paise", value_text: "120000000" },
    ], model_used: "beam-free", created_at: "2026-01-01T00:00:00Z" });
    uploadApi.submitOffer.mockResolvedValue({ offer_id: "offer-1", offer_trust_id: "OT-2026-000001", authenticity_status: "PENDING_VERIFICATION", lifecycle_status: "OFFERED", processing_status: "QUEUED", job_id: "job-2" });
  });

  it("asks the Candidate to allow document analysis instead of typing a Consent ID", async () => {
    renderPage();
    expect(screen.queryByLabelText(/Analysis Consent ID/)).not.toBeInTheDocument();
    chooseFile();
    await screen.findByRole("heading", { name: "Allow document analysis" });
    expect(uploadApi.ingestQuote).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Allow document analysis" }));
    await screen.findByText(/ADAPI quote: 2 credits/);
    expect(consentApi).toHaveBeenCalledTimes(1);
    expect(uploadApi.ingestQuote).toHaveBeenCalledWith(expect.objectContaining({ analysis_consent_id: "consent-1" }));
  });

  it("submits reviewed fields in rupees and clears the sensitive draft on completion", async () => {
    sessionStorage.setItem("offertrust-offer-draft", JSON.stringify({ company_legal_name: "Old draft" }));
    renderPage();
    chooseFile();
    fireEvent.click(await screen.findByRole("button", { name: "Allow document analysis" }));
    await screen.findByRole("button", { name: "Confirm cost and upload" });
    fireEvent.click(screen.getByRole("button", { name: "Confirm cost and upload" }));
    await screen.findByText("Review extracted fields");
    expect(screen.getByLabelText("CTC")).toHaveValue("1200000");
    fireEvent.click(screen.getByRole("button", { name: "Submit reviewed offer" }));
    await screen.findByText(/Offer submitted from the reviewed document/);
    expect(uploadApi.submitOffer).toHaveBeenCalledWith(expect.objectContaining({ ctc_paise: 120000000, document_id: "doc-1", analysis_consent_id: "consent-1" }));
    expect(sessionStorage.getItem("offertrust-offer-draft")).toBeNull();
    await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent("/candidate/offers/offer-1"));
  });

  it("stores only backend-accepted structured fields with a valid work mode", () => {
    renderStructuredPage();
    fireEvent.change(screen.getByLabelText("Legal name"), { target: { value: "Acme Technologies" } });
    fireEvent.change(screen.getByLabelText("Job title"), { target: { value: "Software Engineer" } });
    fireEvent.change(screen.getByLabelText("Issue date"), { target: { value: "2026-11-29" } });
    fireEvent.change(screen.getByLabelText("CTC per year (INR)"), { target: { value: "12,00,000" } });
    fireEvent.click(screen.getByRole("button", { name: "Review submission" }));

    const draft = JSON.parse(sessionStorage.getItem("offertrust-offer-draft") ?? "{}") as Record<string, unknown>;
    const allowed = ["company_legal_name", "candidate_full_name", "job_title", "currency", "issue_date", "cin", "website", "gstin", "hr_email", "department", "employment_type", "work_mode", "acceptance_deadline", "joining_date", "ctc_paise", "fixed_paise", "variable_paise", "joining_bonus_paise", "other_components_paise"];
    expect(Object.keys(draft).every((key) => allowed.includes(key))).toBe(true);
    expect(draft.work_mode).toBe("ON_SITE");
    expect(draft.ctc_paise).toBe(120000000);
    expect(draft.ctc).toBeUndefined();
    expect(screen.getByTestId("location")).toHaveTextContent("/candidate/offers/new/review");
  });

  it("offers safe structured entry when ADAPI cannot quote", async () => {
    uploadApi.ingestQuote.mockRejectedValue(new ApiError(502, "EXTERNAL_UNAVAILABLE", "ADAPI is unavailable right now. Try again later or use structured entry.", {}, "request-quote-1"));
    renderPage();
    chooseFile();
    fireEvent.click(await screen.findByRole("button", { name: "Allow document analysis" }));
    await screen.findByText(/ADAPI is unavailable right now/);
    expect(screen.getByText("Request ID: request-quote-1")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Use structured entry" }));
    await screen.findByRole("heading", { name: "Company" });
  });
});
