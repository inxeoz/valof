import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

vi.mock("../api/endpoints", () => ({ api: { reviews: vi.fn(), reviewDecision: vi.fn() } }));

import { api } from "../api/endpoints";
import { ReviewDecisionPage } from "./ReviewDecisionPage";

describe("ReviewDecisionPage", () => {
  it("uses detail and nested authenticity from the real review payload", async () => {
    vi.mocked(api.reviews).mockResolvedValue({
      items: [{ id: "rf-1", offer_id: "o-1", offer_trust_id: "OT-1", reason_code: "DUPLICATE_OFFER", detail: "Offer was submitted twice.", state: "OPEN", current_statuses: { authenticity: "PENDING_VERIFICATION", lifecycle: "OFFERED" } }],
      total: 1, limit: 20, offset: 0,
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/reviewer/cases/review/rf-1"]}><Routes><Route path="/reviewer/cases/review/:id" element={<ReviewDecisionPage />} /></Routes></MemoryRouter></QueryClientProvider>);
    expect(await screen.findByText("Offer was submitted twice.")).toBeInTheDocument();
    expect(screen.getByText("PENDING VERIFICATION")).toBeInTheDocument();
    expect(screen.queryByText("Evidence summary")).not.toBeInTheDocument();
  });
});
