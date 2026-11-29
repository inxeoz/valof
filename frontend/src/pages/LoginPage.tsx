import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/useAuth";
import { Button, ErrorNotice, Field, Input } from "../components/ui";

export function LoginPage() {
  const { user, login, register } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [pending, setPending] = useState(false);
  if (user) return <Navigate to={(location.state as { from?: string } | null)?.from ?? (user.role === "CANDIDATE" ? "/candidate/offers" : user.role === "HR" ? "/hr" : user.role === "ADMIN" ? "/admin" : "/reviewer/cases")} replace />;

  async function submit(event: FormEvent) {
    event.preventDefault(); setError(null); setPending(true);
    try {
      if (mode === "register") { await register({ email, password, full_name: fullName, phone: phone || undefined }); navigate("/candidate/offers"); }
      else { const result = await login(email, password); navigate(result.role === "ADMIN" ? "/admin" : result.workspace || "/candidate/offers"); }
    } catch (cause) { setError(cause); }
    finally { setPending(false); }
  }

  return <main className="login-shell"><section className="login-panel"><div className="brand">OfferTrust</div><h1>{mode === "login" ? "Sign in" : "Create Candidate account"}</h1><p className="muted">{mode === "login" ? "Use your registered work or personal email." : "Registration creates a Candidate account. Company accounts are invited by an administrator."}</p><div className="tabs" role="tablist" aria-label="Account access"><button id="login-tab-signin" role="tab" aria-selected={mode === "login"} aria-controls="login-panel" className={mode === "login" ? "active" : ""} onClick={() => { setMode("login"); setError(null); }}>Sign in</button><button id="login-tab-register" role="tab" aria-selected={mode === "register"} aria-controls="login-panel" className={mode === "register" ? "active" : ""} onClick={() => { setMode("register"); setError(null); }}>Register as Candidate</button></div>{error ? <ErrorNotice id="login-error" error={error} fallback="Sign in failed." /> : null}<div id="login-panel" role="tabpanel" aria-labelledby={mode === "login" ? "login-tab-signin" : "login-tab-register"}><form onSubmit={submit} className="field-grid" aria-describedby={error ? "login-error" : undefined}>{mode === "register" && <Field label="Full name" required full><Input autoComplete="name" value={fullName} onChange={(e) => setFullName(e.target.value)} required /></Field>}<Field label="Email" required full><Input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></Field><Field label="Password" required full hint={mode === "register" ? "Use at least 12 characters." : undefined}><Input type="password" autoComplete={mode === "login" ? "current-password" : "new-password"} minLength={mode === "register" ? 12 : undefined} value={password} onChange={(e) => setPassword(e.target.value)} required /></Field>{mode === "register" && <Field label="Phone" full><Input type="tel" autoComplete="tel" value={phone} onChange={(e) => setPhone(e.target.value)} /></Field>}<div className="full actions"><Button type="submit" variant="primary" disabled={pending} aria-describedby={error ? "login-error" : undefined}>{pending ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}</Button></div></form></div></section></main>;
}
