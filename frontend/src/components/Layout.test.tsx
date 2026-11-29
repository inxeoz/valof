import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type { NotificationItem } from "../api/types";
import { ApiError } from "../api/client";

vi.mock("../auth/useAuth", () => ({ useAuth: () => ({ user: { id: "u1", role: "CANDIDATE", full_name: "Asha" }, logout: vi.fn() }) }));
vi.mock("../api/endpoints", () => ({ api: { notifications: vi.fn() } }));

import { api } from "../api/endpoints";
import { Layout } from "./Layout";

const item = (id: string, read: boolean): NotificationItem => ({ id, title: "Update", body: "Workspace update", link: "/candidate/offers/O-1", event_type: "OFFER_SUBMITTED", subject_id: "O-1", read, created_at: "2026-11-28T10:00:00Z" });

describe("Layout inbox", () => {
  it("links to the inbox from the workspace header and shows the unread count", async () => {
    vi.mocked(api.notifications).mockResolvedValue({ items: [item("n1", false), item("n2", false), item("n3", true)], total: 3, limit: 20, offset: 0 });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/notifications"]}><Layout /></MemoryRouter></QueryClientProvider>);
    const link = await screen.findByRole("link", { name: "Notifications, 2 unread" });
    expect(link).toHaveAttribute("href", "/notifications");
    expect(link).toHaveTextContent("2");
  });

  it("does not claim zero unread when the notification query fails", async () => {
    vi.mocked(api.notifications).mockRejectedValue(new ApiError(500, "PROCESSING_FAILED", "Notifications are unavailable.", {}, "req-9"));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/notifications"]}><Layout /></MemoryRouter></QueryClientProvider>);
    const link = await screen.findByRole("link", { name: /unread count unavailable/ });
    expect(link).toHaveAttribute("href", "/notifications");
    expect(link).toHaveTextContent("!");
    expect(link).not.toHaveTextContent("0");
    expect(link).toHaveAccessibleName(/Notifications are unavailable/);
    expect(link).toHaveAccessibleName(/req-9/);
  });
});
