import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../api/endpoints", () => ({ api: {
  reports: vi.fn(),
  submitReport: vi.fn(),
  appeal: vi.fn(),
} }));
vi.mock("../auth/useAuth", () => ({ useAuth: () => ({ user: { id: "user-1", role: "CANDIDATE" } }) }));
import { api } from "../api/endpoints";
import { ReportsPage } from "./ReportsPage";

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<MemoryRouter><QueryClientProvider client={client}><ReportsPage /></QueryClientProvider></MemoryRouter>);
}

describe("ReportsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.reports).mockResolvedValue({ items: [{ report_id: "FR-1", subject_type: "CANDIDATE", subject_id: "user-1", state: "REPORTED", created_at: "2026-11-29T00:00:00Z" }], total: 1, limit: 20, offset: 0 });
    vi.mocked(api.submitReport).mockResolvedValue({ report_id: "FR-2", subject_type: "CANDIDATE", subject_id: "user-1", state: "REPORTED", created_at: "2026-11-29T01:00:00Z" });
  });

  it("submits a self-report for the signed-in user", async () => {
    renderPage();
    fireEvent.change(screen.getByLabelText("Allegation"), { target: { value: "My account details were used without my consent." } });
    fireEvent.click(screen.getByRole("button", { name: "Submit report" }));
    await waitFor(() => expect(api.submitReport).toHaveBeenCalledWith({ subject_type: "CANDIDATE", subject_id: "user-1", allegation: expect.stringContaining("Self-report by the account holder.") }));
  });

  it("renders only report fields returned by the API", async () => {
    renderPage();
    expect(await screen.findByText("FR-1")).toBeInTheDocument();
    expect(screen.getByText("CANDIDATE")).toBeInTheDocument();
    expect(screen.queryByRole("columnheader", { name: "Allegation" })).not.toBeInTheDocument();
  });
});
