import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import type { NotificationItem } from "../api/types";

vi.mock("../auth/useAuth", () => ({ useAuth: () => ({ user: { id: "u1", role: "CANDIDATE", full_name: "Asha" } }) }));
vi.mock("../api/endpoints", () => ({ api: { notifications: vi.fn(), setNotificationRead: vi.fn() } }));

import { api } from "../api/endpoints";
import { NotificationsPage } from "./NotificationsPage";

const unread: NotificationItem = { id: "n1", title: "Offer submitted", body: "Your offer was submitted for verification.", link: "/candidate/offers/O-1", event_type: "OFFER_SUBMITTED", subject_id: "O-1", read: false, created_at: "2026-11-28T10:00:00Z" };
const read: NotificationItem = { id: "n2", title: "Request requires attention", body: "A verification request requires attention.", link: "/hr/verification-requests/V-1", event_type: "VERIFICATION_REQUEST_RECEIVED", subject_id: "V-1", read: true, created_at: "2026-11-27T10:00:00Z" };

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter><NotificationsPage /></MemoryRouter></QueryClientProvider>);
}

beforeEach(() => {
  vi.mocked(api.notifications).mockResolvedValue({ items: [unread, read], total: 2, limit: 20, offset: 0 });
  vi.mocked(api.setNotificationRead).mockResolvedValue(unread);
});

describe("NotificationsPage", () => {
  it("shows safe content and only links to the signed-in workspace", async () => {
    renderPage();
    expect(screen.getByText("Loading notifications")).toBeInTheDocument();
    expect(await screen.findByText("Offer submitted")).toBeInTheDocument();
    expect(screen.getByText("Your offer was submitted for verification.")).toBeInTheDocument();
    expect(screen.getByText("Request requires attention")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Open subject" })).toHaveLength(1);
    expect(screen.getByRole("link", { name: "Open subject" })).toHaveAttribute("href", "/candidate/offers/O-1");
  });

  it("persists read and unread state through the API", async () => {
    let stored = [unread, read];
    vi.mocked(api.notifications).mockImplementation(async () => ({ items: stored, total: stored.length, limit: 20, offset: 0 }));
    vi.mocked(api.setNotificationRead).mockImplementation(async (id, value) => {
      stored = stored.map((item) => item.id === id ? { ...item, read: value } : item);
      return stored.find((item) => item.id === id)!;
    });
    renderPage();
    const row = (await screen.findByText("Offer submitted")).closest("li")!;
    await userEvent.click(within(row).getByRole("button", { name: "Mark notification read" }));
    await waitFor(() => expect(api.setNotificationRead).toHaveBeenCalledWith("n1", true));
    await waitFor(() => expect(within(row).getByRole("button", { name: "Mark notification unread" })).toBeInTheDocument());
    await userEvent.click(within(row).getByRole("button", { name: "Mark notification unread" }));
    await waitFor(() => expect(api.setNotificationRead).toHaveBeenCalledWith("n1", false));
    await waitFor(() => expect(within(row).getByRole("button", { name: "Mark notification read" })).toBeInTheDocument());
  });

  it("shows an empty state when the inbox has no items", async () => {
    vi.mocked(api.notifications).mockResolvedValueOnce({ items: [], total: 0, limit: 20, offset: 0 });
    renderPage();
    expect(await screen.findByText("No notifications")).toBeInTheDocument();
  });

  it("shows an error state with a retry action", async () => {
    vi.mocked(api.notifications).mockRejectedValueOnce(new ApiError(502, "EXTERNAL_UNAVAILABLE", "Notifications are unavailable.", {}, "request-notifications-1"));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent("Notifications are unavailable.");
    expect(screen.getByRole("alert")).toHaveTextContent("Request ID: request-notifications-1");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("rolls back a failed read-state mutation and retries the same change", async () => {
    let stored = [unread, read];
    vi.mocked(api.notifications).mockImplementation(async () => ({ items: stored, total: stored.length, limit: 20, offset: 0 }));
    vi.mocked(api.setNotificationRead).mockRejectedValueOnce(new ApiError(500, "PROCESSING_FAILED", "The read state could not be saved.", {}, "request-read-state-1"));
    vi.mocked(api.setNotificationRead).mockImplementationOnce(async (id, value) => {
      stored = stored.map((item) => item.id === id ? { ...item, read: value } : item);
      return stored.find((item) => item.id === id)!;
    });
    renderPage();
    const row = (await screen.findByText("Offer submitted")).closest("li")!;
    await userEvent.click(within(row).getByRole("button", { name: "Mark notification read" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Request ID: request-read-state-1");
    expect(within(row).getByRole("button", { name: "Mark notification read" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Retry read state change" }));
    await waitFor(() => expect(api.setNotificationRead).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(within(row).getByRole("button", { name: "Mark notification unread" })).toBeInTheDocument());
  });
});
