import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useContext } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "./AuthContext";
import { SessionErrorContext } from "./auth-context";
import { AuthContext } from "./auth-context";

function Probe() {
  const auth = useContext(AuthContext);
  const session = useContext(SessionErrorContext);
  return <>
    <span data-testid="user">{auth?.user?.id ?? "none"}</span>
    <span data-testid="session-error">{session.error instanceof Error ? session.error.message : "none"}</span>
    <button onClick={session.retry}>Retry</button>
  </>;
}

function renderProvider() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><AuthProvider><Probe /></AuthProvider></QueryClientProvider>);
}

afterEach(() => vi.unstubAllGlobals());

describe("AuthProvider session errors", () => {
  it("exposes a non-401 session failure for retry without dropping the user state silently", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({ error: { code: "PROCESSING_FAILED", message: "Session check unavailable.", request_id: "req-s1" } }), { status: 500 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ id: "u1", email: "candidate@example.com", role: "CANDIDATE", full_name: "Asha", company_id: null, memberships: [], is_active: true }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    renderProvider();
    await screen.findByTestId("session-error");
    await waitFor(() => expect(screen.getByTestId("session-error")).toHaveTextContent("Session check unavailable."));
    expect(screen.getByTestId("user")).toHaveTextContent("none");
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(screen.getByTestId("user")).toHaveTextContent("u1"));
    expect(screen.getByTestId("session-error")).toHaveTextContent("none");
  });
});
