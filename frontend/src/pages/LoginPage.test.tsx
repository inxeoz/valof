import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const auth = vi.hoisted(() => ({ state: { user: null as null | { id: string; role: "ADMIN"; full_name: string } }, login: vi.fn(), register: vi.fn() }));

vi.mock("../auth/useAuth", () => ({ useAuth: () => ({ user: auth.state.user, login: auth.login, register: auth.register }) }));

import { LoginPage } from "./LoginPage";

function renderLogin() {
  return render(<MemoryRouter initialEntries={["/login"]}><Routes>
    <Route path="/login" element={<LoginPage />} />
    <Route path="/admin" element={<span>Admin dashboard target</span>} />
    <Route path="/reviews" element={<span>Reviews target</span>} />
    <Route path="/candidate/offers" element={<span>Candidate target</span>} />
  </Routes></MemoryRouter>);
}

beforeEach(() => {
  vi.clearAllMocks();
  auth.state.user = null;
});

describe("Admin login landing", () => {
  it("sends an admin to /admin even when the backend returns the reviewer workspace", async () => {
    auth.login.mockResolvedValue({ user_id: "admin-1", email: "admin@example.com", role: "ADMIN", company_id: null, memberships: [], workspace: "/reviews" });
    renderLogin();
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "admin@example.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "secret" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Admin dashboard target")).toBeInTheDocument();
    expect(screen.queryByText("Reviews target")).not.toBeInTheDocument();
  });

  it("redirects an already signed-in admin away from the login screen", () => {
    auth.state.user = { id: "admin-1", role: "ADMIN", full_name: "Avery Admin" };
    renderLogin();
    expect(screen.getByText("Admin dashboard target")).toBeInTheDocument();
  });
});
