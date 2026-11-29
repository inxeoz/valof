import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

vi.mock("../api/endpoints", () => ({ api: { reviews: vi.fn(), fraudCases: vi.fn() } }));

import { api } from "../api/endpoints";
import { ReviewerCasesPage } from "./ReviewerCasesPage";

describe("ReviewerCasesPage", () => {
  it("renders the fields the review API actually returns", async () => {
    vi.mocked(api.reviews).mockResolvedValue({
      items: [{ id: "rf-1", offer_id: "o-1", offer_trust_id: "OT-1", reason_code: "DUPLICATE_OFFER", detail: "Two letters share a document hash.", state: "OPEN", current_statuses: { authenticity: "PENDING_VERIFICATION", lifecycle: "OFFERED" } }],
      total: 1, limit: 20, offset: 0,
    });
    vi.mocked(api.fraudCases).mockResolvedValue({
      items: [{ id: "fc-1", case_id: "FC-1", state: "UNDER_REVIEW", subject_type: "OFFER", subject_id: "o-1", finding: "Conflicting salary evidence", appeal_state: null }],
      total: 1, limit: 20, offset: 0,
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><MemoryRouter><ReviewerCasesPage /></MemoryRouter></QueryClientProvider>);
    expect(await screen.findByText("Two letters share a document hash.")).toBeInTheDocument();
    expect(screen.getByText("PENDING VERIFICATION")).toBeInTheDocument();
    expect(screen.getByText("OFFER")).toBeInTheDocument();
    expect(screen.getByText("Conflicting salary evidence")).toBeInTheDocument();
  });
});
