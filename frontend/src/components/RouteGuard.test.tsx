import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import { SessionErrorContext } from "../auth/auth-context";
import { RouteGuard } from "./RouteGuard";

const auth = vi.hoisted(() => ({ user: null as null | { id: string; role: "CANDIDATE"; full_name: string }, loading: false }));
vi.mock("../auth/useAuth", () => ({ useAuth: () => ({ user: auth.user, loading: auth.loading }) }));

function LocationProbe() {
  return <span data-testid="location">{useLocation().pathname}</span>;
}

function renderGuard(error: unknown = null, retry = vi.fn()) {
  return render(<MemoryRouter initialEntries={["/candidate/offers"]}><SessionErrorContext.Provider value={{ error, retry }}><Routes>
    <Route element={<RouteGuard roles={["CANDIDATE"]}><div>Secret</div></RouteGuard>}>
      <Route path="/candidate/offers" element={<span>Offers</span>} />
    </Route>
    <Route path="/login" element={<LocationProbe />} />
  </Routes></SessionErrorContext.Provider></MemoryRouter>);
}

beforeEach(() => {
  auth.user = { id: "u1", role: "CANDIDATE", full_name: "Asha" };
  auth.loading = false;
});

describe("RouteGuard", () => {
  it("renders 403 content when the role does not match", () => {
    render(<MemoryRouter><RouteGuard roles={["HR"]}><div>Secret</div></RouteGuard></MemoryRouter>);
    expect(screen.getByRole("heading", { name: "403 FORBIDDEN" })).toBeInTheDocument();
    expect(screen.queryByText("Secret")).not.toBeInTheDocument();
  });

  it("shows a retryable session error instead of redirecting on a non-401 failure", async () => {
    auth.user = null;
    const retry = vi.fn();
    renderGuard(new ApiError(500, "PROCESSING_FAILED", "Session check unavailable.", {}, "req-123"), retry);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Session check unavailable.");
    expect(alert).toHaveTextContent("PROCESSING_FAILED");
    expect(alert).toHaveTextContent("req-123");
    expect(screen.queryByTestId("location")).not.toBeInTheDocument();
    expect(screen.queryByText("Secret")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(retry).toHaveBeenCalledTimes(1);
  });

  it("keeps the login redirect for a 401 session failure", async () => {
    auth.user = null;
    renderGuard(new ApiError(401, "AUTH_UNAUTHORIZED", "Sign in to continue."));
    expect(await screen.findByTestId("location")).toHaveTextContent("/login");
  });
});
