import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../api/endpoints", () => ({ api: {
  offer: vi.fn(), passport: vi.fn(), evidence: vi.fn(), reportOffer: vi.fn(), lifecycle: vi.fn(),
  createOfferConsent: vi.fn(), requestVerification: vi.fn(),
} }));
vi.mock("../auth/useAuth", () => ({ useAuth: () => ({ user: { id: "candidate-1", role: "CANDIDATE", full_name: "Asha R." } }) }));
import { api } from "../api/endpoints";
import { OfferDetailPage } from "./OfferDetailPage";

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<MemoryRouter initialEntries={["/candidate/offers/offer-1"]}><QueryClientProvider client={client}><Routes><Route path="/candidate/offers/:id" element={<OfferDetailPage />} /></Routes></QueryClientProvider></MemoryRouter>);
}

describe("OfferDetailPage company confirmation", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.offer).mockResolvedValue({ offer_id: "offer-1", offer_trust_id: "OT-1", company_name: "Acme", job_title: "Engineer", authenticity_status: "PENDING_VERIFICATION", lifecycle_status: "OFFERED", processing_status: "QUEUED", fields: { currency: "INR" }, visible_fields: [], compensation_visible: false });
    vi.mocked(api.passport).mockResolvedValue({ offer_trust_id: "OT-1", authenticity: { status: "PENDING_VERIFICATION", reason_code: "PENDING", explanation: "Not yet verified." }, lifecycle: { status: "OFFERED" }, processing: { status: "QUEUED" }, verified: [], not_verified: [], evidence: [], limitations: [] });
    vi.mocked(api.evidence).mockResolvedValue({ items: [], total: 0, limit: 20, offset: 0 });
    vi.mocked(api.createOfferConsent).mockResolvedValue({ consent_id: "CR-1", id: "row-1", state: "APPROVED", approved_fields: ["candidate_full_name", "job_title", "issue_date"], expires_at: "2099-01-01T00:00:00Z", grant_id: null });
    vi.mocked(api.requestVerification).mockResolvedValue({ request_id: "VR-1", state: "AWAITING_RESPONSE", expires_at: "2099-01-01T01:00:00Z", offer_trust_id: "OT-1" });
  });

  it("creates a company-contact Consent before sending the verification request", async () => {
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Share selected fields" }));
    fireEvent.change(screen.getByLabelText(/Recipient email/), { target: { value: "hr@acme.example" } });
    fireEvent.click(screen.getByRole("button", { name: "Send request" }));

    await waitFor(() => expect(api.createOfferConsent).toHaveBeenCalledWith("offer-1", ["candidate_full_name", "job_title", "issue_date"], expect.any(String)));
    const expiresAt = vi.mocked(api.createOfferConsent).mock.calls[0][2];
    expect(Date.parse(expiresAt)).toBeGreaterThan(Date.now());
    await waitFor(() => expect(api.requestVerification).toHaveBeenCalledWith("offer-1", expect.objectContaining({ consent_id: "CR-1", recipient_email: "hr@acme.example" })));
    expect(await screen.findByText(/Request VR-1 is awaiting company response/)).toBeInTheDocument();
  });
});
