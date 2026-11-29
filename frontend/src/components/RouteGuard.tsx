import { useContext, type ReactNode } from "react";
import { Navigate, Outlet, useLocation } from "react-router-dom";
import { ApiError } from "../api/client";
import { SessionErrorContext } from "../auth/auth-context";
import { useAuth } from "../auth/useAuth";
import { Button, ErrorNotice, Loading } from "./ui";
import type { Role } from "../api/types";

export function RouteGuard({ roles, children }: { roles: Role[]; children?: ReactNode }) {
  const { user, loading } = useAuth();
  const sessionError = useContext(SessionErrorContext);
  const location = useLocation();
  if (loading) return <Loading label="Checking your session" />;
  if (!user) {
    const unauthorized = sessionError.error instanceof ApiError && sessionError.error.status === 401;
    if (sessionError.error && !unauthorized) return <div className="shell"><section className="panel"><h1>Session unavailable</h1><ErrorNotice error={sessionError.error} fallback="Your session could not be checked." /><div className="actions"><Button variant="primary" onClick={sessionError.retry}>Try again</Button></div></section></div>;
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  if (!roles.includes(user.role)) {
    const home = user.role === "CANDIDATE" ? "/candidate/offers" : user.role === "HR" ? "/hr" : user.role === "ADMIN" ? "/admin" : "/reviewer/cases";
    return <div className="shell"><div className="empty"><h1>403 FORBIDDEN</h1><p>This workspace is not available for your role.</p><a href={home}>Go to your workspace</a></div></div>;
  }
  return children ?? <Outlet />;
}
