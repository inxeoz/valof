import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/useAuth";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "../api/endpoints";
import { notificationKeys } from "../lib/notifications";
import { errorInfo } from "../lib/errors";
import { Button, ErrorNotice } from "./ui";

const links: Record<string, { to: string; label: string }[]> = {
  CANDIDATE: [{ to: "/candidate/offers", label: "Offers" }, { to: "/candidate/consents", label: "Consents" }, { to: "/candidate/reports", label: "Reports" }, { to: "/candidate/audit", label: "Audit" }],
  HR: [{ to: "/hr", label: "Dashboard" }, { to: "/hr/verification-requests", label: "Verification requests" }, { to: "/hr/consents", label: "Consent grants" }],
  REVIEWER: [{ to: "/reviewer/cases", label: "Review queue" }],
  ADMIN: [{ to: "/admin", label: "Dashboard" }, { to: "/reviewer/cases", label: "Review queue" }, { to: "/admin/audit", label: "Audit Log" }],
};

export function Layout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const signOut = useMutation({ mutationFn: () => logout(), onSuccess: () => navigate("/login", { replace: true }) });
  const unread = useQuery({ queryKey: notificationKeys.list(user?.id), queryFn: () => api.notifications(), enabled: !!user, select: (result) => result.items.filter((item) => !item.read).length });
  if (!user) return null;
  const workspace = links[user.role];
  const unreadInfo = unread.error ? errorInfo(unread.error, "The unread count could not be loaded.") : null;
  const unreadLabel = unreadInfo
    ? `Notifications, unread count unavailable. ${unreadInfo.message} ${unreadInfo.action}${unreadInfo.code ? ` Code: ${unreadInfo.code}` : ""}${unreadInfo.requestId ? ` Request ID: ${unreadInfo.requestId}` : ""}`
    : `Notifications, ${unread.data ?? 0} unread`;
  return <><a className="skip-link" href="#main-content">Skip to main content</a><header className="topbar"><div className="topbar-inner"><NavLink to={workspace[0].to} className="brand">OfferTrust</NavLink><nav className="tabs top-tabs" aria-label="Workspace">{workspace.map((link) => <NavLink key={link.to} to={link.to} className={({ isActive }) => isActive ? "active" : ""}>{link.label}</NavLink>)}</nav><div className="who"><NavLink to="/notifications" className={({ isActive }) => `inbox-link${isActive ? " active" : ""}`} aria-label={unreadLabel} title={unreadInfo ? unreadLabel : undefined}>Inbox <span className="inbox-count" aria-hidden="true">{unread.error ? "!" : unread.data ?? 0}</span></NavLink><span>{user.role} · {user.full_name}</span>{signOut.error ? <ErrorNotice error={signOut.error} fallback="Could not sign out. Try again." /> : null}<Button className="small" onClick={() => signOut.mutate()} disabled={signOut.isPending}>Sign out</Button></div></div></header><main id="main-content" tabIndex={-1} className="shell"><Outlet /></main></>;
}
