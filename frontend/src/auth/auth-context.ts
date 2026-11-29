import { createContext } from "react";
import type { LoginResponse, SessionUser } from "../api/types";

export interface AuthValue {
  user: SessionUser | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<LoginResponse>;
  register: (input: { email: string; password: string; full_name: string; phone?: string }) => Promise<void>;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
}

export const AuthContext = createContext<AuthValue | null>(null);

export interface SessionErrorState {
  error: unknown;
  retry: () => void;
}

export const SessionErrorContext = createContext<SessionErrorState>({ error: null, retry: () => {} });
