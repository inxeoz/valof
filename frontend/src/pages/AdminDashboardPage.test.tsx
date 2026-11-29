import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Page } from "../api/types";
import { ApiError } from "../api/client";

vi.mock("../api/endpoints", () => ({ api: {
  adminUsers: vi.fn(), createAdminUser: vi.fn(), patchAdminUser: vi.fn(),
  companies: vi.fn(), company: vi.fn(), createCompany: vi.fn(),
  companyMembers: vi.fn(), addCompanyMember: vi.fn(), patchCompanyMember: vi.fn(),
  reviews: vi.fn(),
} }));
vi.mock("../auth/useAuth", () => ({ useAuth: () => ({ user: { id: "admin-1", role: "ADMIN", full_name: "Avery Admin" } }) }));

import { api } from "../api/endpoints";
import { AdminDashboardPage } from "./AdminDashboardPage";

const adminApi = vi.mocked(api);
const company = { id: "c1", legal_name: "Acme Technologies", brand_name: "Acme", cin: "CIN-1", snapshot_status: "PENDING" };
const users = [
  { id: "admin-1", email: "admin@example.com", full_name: "Avery Admin", role: "ADMIN" as const, company_id: null, is_active: true },
  { id: "hr-1", email: "hr@example.com", full_name: "Hari HR", role: "HR" as const, company_id: "c1", is_active: true },
];
const members = [
  { user_id: "hr-1", email: "hr@example.com", full_name: "Hari HR", role: "ISSUER" as const, is_active: true },
];

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<MemoryRouter><QueryClientProvider client={client}><AdminDashboardPage /></QueryClientProvider></MemoryRouter>);
}

function page<T>(items: T[], total = items.length): Page<T> {
  return { items, total, limit: 20, offset: 0 };
}

beforeEach(() => {
  vi.clearAllMocks();
  adminApi.adminUsers.mockImplementation(async (query) => query?.limit ? page(users, 3) : page(users, 2));
  adminApi.companies.mockImplementation(async (query) => query?.limit ? page([company], 2) : page([company], 1));
  adminApi.reviews.mockResolvedValue(page([], 5));
  adminApi.company.mockResolvedValue(company);
  adminApi.companyMembers.mockResolvedValue(page(members));
  adminApi.createAdminUser.mockResolvedValue({ user_id: "u2", email: "new@example.com", role: "HR", company_id: "c1", created_at: "2026-11-29T00:00:00Z" });
  adminApi.createCompany.mockResolvedValue({ ...company, id: "c2", legal_name: "New Company" });
  adminApi.patchAdminUser.mockResolvedValue({ user_id: "hr-1", is_active: false });
  adminApi.addCompanyMember.mockResolvedValue(members[0]);
  adminApi.patchCompanyMember.mockResolvedValue(members[0]);
});

describe("Admin dashboard", () => {
  it("shows real summary counts and links to the review queue and audit log", async () => {
    renderPage();
    expect(await screen.findByLabelText("Users: 3")).toBeInTheDocument();
    expect(screen.getByLabelText("Companies: 2")).toBeInTheDocument();
    expect(screen.getByLabelText("Pending reviews: 5")).toBeInTheDocument();
    expect(adminApi.reviews).toHaveBeenCalledWith({ state: "OPEN", limit: 1 });
    expect(screen.getByRole("link", { name: "Review queue" })).toHaveAttribute("href", "/reviewer/cases");
    expect(screen.getByRole("link", { name: "Audit Log" })).toHaveAttribute("href", "/admin/audit");
    expect(await screen.findByText("hr@example.com")).toBeInTheDocument();
    expect((await screen.findAllByRole("cell", { name: /Acme Technologies/ })).length).toBeGreaterThan(0);
  });

  it("onboards an HR user with an optional Company membership", async () => {
    renderPage();
    fireEvent.change(await screen.findByLabelText("Email"), { target: { value: "new@example.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "StrongPass123" } });
    fireEvent.change(screen.getByLabelText("Full name"), { target: { value: "New User" } });
    fireEvent.change(screen.getByLabelText("Company membership role"), { target: { value: "ISSUER" } });
    await screen.findByRole("option", { name: "Acme Technologies" });
    fireEvent.change(screen.getByLabelText("Company"), { target: { value: "c1" } });
    fireEvent.click(screen.getByRole("button", { name: "Create user" }));
    await waitFor(() => expect(adminApi.createAdminUser).toHaveBeenCalledWith(expect.objectContaining({
      email: "new@example.com", password: "StrongPass123", full_name: "New User", role: "HR", company_id: "c1", membership_role: "ISSUER",
    })));
    expect(await screen.findByText(/Created new@example.com/)).toBeInTheDocument();
  });

  it("deactivates another account but protects the signed-in admin", async () => {
    renderPage();
    const self = await screen.findByRole("button", { name: "Deactivate admin@example.com" });
    expect(self).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Deactivate hr@example.com" }));
    await waitFor(() => expect(adminApi.patchAdminUser).toHaveBeenCalledWith("hr-1", false));
  });

  it("creates a Company and opens its profile and members", async () => {
    renderPage();
    fireEvent.change(await screen.findByLabelText("Legal name"), { target: { value: "New Company" } });
    fireEvent.change(screen.getByLabelText("CIN"), { target: { value: "NEW-CIN" } });
    fireEvent.click(screen.getByRole("button", { name: "Create Company" }));
    await waitFor(() => expect(adminApi.createCompany).toHaveBeenCalledWith(expect.objectContaining({ legal_name: "New Company", cin: "NEW-CIN" })));
    expect(adminApi.company).toHaveBeenCalledWith("c2");
    expect(await screen.findByRole("heading", { name: "Company profile and members" })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Company role for hr@example.com" })).toHaveValue("ISSUER");
    fireEvent.change(screen.getByRole("combobox", { name: "Company role for hr@example.com" }), { target: { value: "VERIFIER" } });
    await waitFor(() => expect(adminApi.patchCompanyMember).toHaveBeenCalledWith("c2", "hr-1", { role: "VERIFIER" }));
    fireEvent.click(screen.getByRole("button", { name: "Deactivate membership for hr@example.com" }));
    await waitFor(() => expect(adminApi.patchCompanyMember).toHaveBeenCalledWith("c2", "hr-1", { is_active: false }));
  });

  it("adds an HR user to the selected Company", async () => {
    renderPage();
    fireEvent.change(await screen.findByLabelText("HR email"), { target: { value: "hr@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Add member" }));
    await waitFor(() => expect(adminApi.addCompanyMember).toHaveBeenCalledWith("c1", { email: "hr@example.com", role: "ISSUER" }));
  });

  it("shows an error state with retry when account loading fails", async () => {
    adminApi.adminUsers.mockImplementation(async (query) => {
      if (!query?.limit) throw new ApiError(500, "PROCESSING_FAILED", "Accounts are unavailable.", {}, "req-12");
      return page(users, 3);
    });
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent("Accounts are unavailable.");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("shows a safe cause, request ID and retry for a failed summary metric", async () => {
    adminApi.adminUsers.mockImplementation(async (query) => {
      if (query?.limit) throw new ApiError(500, "PROCESSING_FAILED", "User summary unavailable.", {}, "req-77");
      return page(users, 2);
    });
    renderPage();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("User summary unavailable.");
    expect(alert).toHaveTextContent("PROCESSING_FAILED");
    expect(alert).toHaveTextContent("req-77");
    expect(screen.getByLabelText("Users: Unavailable")).toBeInTheDocument();
    adminApi.adminUsers.mockImplementation(async () => page(users, 3));
    await userEvent.click(screen.getByRole("button", { name: "Retry Users count" }));
    expect(await screen.findByLabelText("Users: 3")).toBeInTheDocument();
  });
});
