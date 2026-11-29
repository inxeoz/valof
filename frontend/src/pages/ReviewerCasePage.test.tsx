import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

vi.mock("../api/endpoints", () => ({ api: { fraudCase: vi.fn(), fraudDecision: vi.fn() } }));

import { api } from "../api/endpoints";
import { ReviewerCasePage } from "./ReviewerCasePage";

describe("ReviewerCasePage", () => {
  it("offers appeal outcomes when the detail payload includes one appeal", async () => {
    vi.mocked(api.fraudCase).mockResolvedValue({
      id: "fc-1", case_id: "FC-1", state: "APPEALED", subject_type: "OFFER", subject_id: "o-1",
      finding: "Sustained fake offer", appeal: { appeal_id: "AP-1", state: "SUBMITTED", grounds: "The salary figure was misread.", decision_reason: null },
      evidence_ids: ["ev-1"], decision_history: [],
    });
    vi.mocked(api.fraudDecision).mockResolvedValue({});
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const user = userEvent.setup();
    render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/reviewer/cases/fc-1"]}><Routes><Route path="/reviewer/cases/:id" element={<ReviewerCasePage />} /></Routes></MemoryRouter></QueryClientProvider>);
    expect(await screen.findByText("The salary figure was misread.")).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Uphold finding" })).toBeInTheDocument();
    await user.selectOptions(screen.getByRole("combobox"), "UPHELD");
    await user.type(screen.getByRole("textbox", { name: /Reason/i }), "The original evidence supports the offer.");
    await user.click(screen.getByRole("button", { name: "Record decision" }));
    expect(api.fraudDecision).toHaveBeenCalledWith("fc-1", "UPHELD", "The original evidence supports the offer.");
  });
});
