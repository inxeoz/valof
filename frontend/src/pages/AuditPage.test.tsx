import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { AuditPage } from "./AuditPage";

vi.mock("../api/endpoints", () => ({ api: { audit: vi.fn() } }));
vi.mock("../auth/useAuth", () => ({ useAuth: () => ({ user: { role: "ADMIN", company_id: null } }) }));

import { api } from "../api/endpoints";

describe("AuditPage", () => {
  it("renders the structured actor name and role", async () => {
    vi.mocked(api.audit).mockResolvedValue({
      items: [{
        id: "audit-1",
        actor: { user_id: "admin-1", full_name: "Avery Admin", role: "ADMIN" },
        action: "USER_REGISTERED",
        subject_type: "USER",
        subject_id: "user-1",
        reason: "Admin onboarding",
        occurred_at: "2026-11-29T10:00:00Z",
        request_id: "request-1",
      }],
      total: 1,
      limit: 20,
      offset: 0,
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><AuditPage /></QueryClientProvider>);
    expect(await screen.findByText("Avery Admin")).toBeInTheDocument();
    expect(screen.getByText("ADMIN")).toBeInTheDocument();
    expect(screen.getByText("USER_REGISTERED")).toBeInTheDocument();
  });
});
