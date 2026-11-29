import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";

vi.mock("../api/endpoints", () => ({ api: { submitOffer: vi.fn() } }));
import { api } from "../api/endpoints";
import { ReviewSubmissionPage } from "./ReviewSubmissionPage";

const draft = {
  company_legal_name: "Acme",
  candidate_full_name: "Asha",
  job_title: "Engineer",
  currency: "INR",
  issue_date: "2026-11-29",
};

function renderPage() {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  return render(<MemoryRouter><QueryClientProvider client={client}><ReviewSubmissionPage /></QueryClientProvider></MemoryRouter>);
}

describe("Review submission errors", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    sessionStorage.clear();
    sessionStorage.setItem("offertrust-offer-draft", JSON.stringify(draft));
  });

  it("shows mutation feedback and keeps the draft for retry or editing", async () => {
    vi.mocked(api.submitOffer).mockRejectedValue(new ApiError(409, "CONFLICT", "This offer was already submitted.", {}, "request-submit-1"));
    renderPage();
    fireEvent.click(screen.getByRole("button", { name: "Submit offer" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("This offer was already submitted.");
    expect(alert).toHaveTextContent("Refresh the list and check for an existing or changed record.");
    expect(alert).toHaveTextContent("Code: CONFLICT");
    expect(alert).toHaveTextContent("Request ID: request-submit-1");
    expect(screen.queryByText("Unable to load this page")).not.toBeInTheDocument();
    expect(sessionStorage.getItem("offertrust-offer-draft")).toBe(JSON.stringify(draft));
    expect(screen.getByRole("button", { name: "Retry submission" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Edit details" })).toBeInTheDocument();
  });

  it("shows a safe error when the saved draft is malformed", () => {
    sessionStorage.setItem("offertrust-offer-draft", "not-json");
    renderPage();
    expect(screen.getByRole("alert")).toHaveTextContent("The saved offer draft is invalid.");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});
