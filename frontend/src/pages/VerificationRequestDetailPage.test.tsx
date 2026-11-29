import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../api/endpoints", () => ({ api: { verificationRequest: vi.fn(), respondVerification: vi.fn() } }));
import { api } from "../api/endpoints";
import { VerificationRequestDetailPage } from "./VerificationRequestDetailPage";

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<MemoryRouter initialEntries={["/hr/verification-requests/request-1"]}><QueryClientProvider client={client}><Routes><Route path="/hr/verification-requests/:id" element={<VerificationRequestDetailPage />} /></Routes></QueryClientProvider></MemoryRouter>);
}

describe("VerificationRequestDetailPage response rules", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.verificationRequest).mockResolvedValue({ id: "request-1", offer_trust_id: "OT-1", purpose: "Confirm issuance", requested_fields: ["job_title", "issue_date"], expires_at: "2099-01-01T00:00:00Z", state: "AWAITING_RESPONSE" });
    vi.mocked(api.respondVerification).mockResolvedValue({ request_id: "VR-1", state: "DENIED", confirmed_fields: [], offer_trust_id: "OT-1", authenticity_status: "REJECTED", review_flag_id: null });
  });

  it("blocks a denial without a 20-character reason", async () => {
    renderPage();
    expect(await screen.findByRole("heading", { name: "Respond to verification request" })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Response"), { target: { value: "DENIED" } });
    const submit = screen.getByRole("button", { name: "Submit response" });
    expect(submit).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: "Too short" } });
    expect(submit).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: "The company states this offer was never issued to the candidate." } });
    expect(submit).toBeEnabled();
    fireEvent.click(submit);
    await waitFor(() => expect(api.respondVerification).toHaveBeenCalledWith("request-1", "DENIED", [], "The company states this offer was never issued to the candidate."));
  });

  it("blocks unable-to-verify without a reason", async () => {
    renderPage();
    await screen.findByRole("heading", { name: "Respond to verification request" });
    fireEvent.change(screen.getByLabelText("Response"), { target: { value: "UNABLE_TO_VERIFY" } });
    expect(screen.getByRole("button", { name: "Submit response" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: "The contact could not confirm the record." } });
    expect(screen.getByRole("button", { name: "Submit response" })).toBeEnabled();
  });
});
