import { useCallback, useMemo, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, apiRequest, clearCsrfToken } from "../api/client";
import type { LoginResponse, SessionUser } from "../api/types";
import { AuthContext, SessionErrorContext, type AuthValue, type SessionErrorState } from "./auth-context";

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const session = useQuery({ queryKey: ["session"], queryFn: () => apiRequest<SessionUser>("/auth/me"), retry: false, staleTime: 0 });
  const user = session.data ?? null;
  const loading = session.isLoading;
  const refetchSession = session.refetch;
  const retrySession = useCallback(() => { void refetchSession(); }, [refetchSession]);
  const sessionError = useMemo<SessionErrorState>(() => ({ error: session.error ?? null, retry: retrySession }), [session.error, retrySession]);

  const refresh = useCallback(async () => {
    try {
      const current = await apiRequest<SessionUser>("/auth/me");
      queryClient.setQueryData(["session"], current);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) queryClient.setQueryData(["session"], null);
      else throw error;
    }
  }, [queryClient]);

  const login = useCallback(async (email: string, password: string) => {
    clearCsrfToken();
    const result = await apiRequest<LoginResponse>("/auth/login", { method: "POST", body: { email, password } });
    await refresh();
    queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== "session" });
    return result;
  }, [queryClient, refresh]);

  const register = useCallback(async (input: { email: string; password: string; full_name: string; phone?: string }) => {
    clearCsrfToken();
    await apiRequest("/auth/register/candidate", { method: "POST", body: input });
    await refresh();
    queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== "session" });
  }, [queryClient, refresh]);

  const logout = useCallback(async () => {
    try {
      await apiRequest("/auth/logout", { method: "POST" });
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        clearCsrfToken();
        queryClient.setQueryData(["session"], null);
        queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== "session" });
      }
      throw error;
    }
    clearCsrfToken();
    queryClient.setQueryData(["session"], null);
    queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== "session" });
  }, [queryClient]);

  const value: AuthValue = useMemo(() => ({ user, loading, login, register, logout, refresh }), [user, loading, login, register, logout, refresh]);
  return <AuthContext.Provider value={value}><SessionErrorContext.Provider value={sessionError}>{children}</SessionErrorContext.Provider></AuthContext.Provider>;
}
