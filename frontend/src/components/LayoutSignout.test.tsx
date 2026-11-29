import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import { Layout } from "./Layout";

const { logout } = vi.hoisted(() => ({ logout: vi.fn() }));
vi.mock("../auth/useAuth", () => ({ useAuth: () => ({ user: { id: "u1", role: "CANDIDATE", full_name: "Asha" }, logout }) }));
vi.mock("../api/endpoints", () => ({ api: { notifications: vi.fn().mockResolvedValue({ items: [], total: 0, limit: 20, offset: 0 }) } }));

function LocationProbe() {
  return <span data-testid="location">{useLocation().pathname}</span>;
}

describe("Layout sign out", () => {
  it("shows safe feedback and stays in the workspace when sign out fails", async () => {
    logout.mockRejectedValue(new ApiError(500, "PROCESSING_FAILED", "The request could not be completed. Try again.", {}, "request-logout-1"));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/candidate/audit"]}><Routes><Route element={<Layout />}><Route path="/candidate/audit" element={<div>Audit</div>} /></Route><Route path="/login" element={<LocationProbe />} /></Routes></MemoryRouter></QueryClientProvider>);
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Request ID: request-logout-1");
    expect(screen.getAllByText("Audit")).toHaveLength(2);
  });

  it("calls logout once and returns to the login page", async () => {
    logout.mockResolvedValue(undefined);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/candidate/audit"]}><Routes><Route element={<Layout />}><Route path="/candidate/audit" element={<div>Audit</div>} /></Route><Route path="/login" element={<LocationProbe />} /></Routes></MemoryRouter></QueryClientProvider>);
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(logout).toHaveBeenCalledTimes(1));
    expect(await screen.findByTestId("location")).toHaveTextContent("/login");
  });
});
