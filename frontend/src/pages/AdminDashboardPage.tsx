import { useState, type FormEvent, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api/endpoints";
import type { AdminUserInput, Company, CompanyInput, MembershipRole } from "../api/types";
import { useAuth } from "../auth/useAuth";
import { Button, EmptyState, ErrorNotice, ErrorState, Field, Input, KeyValues, Loading, Notice, PageHead, Select, StatusBadge } from "../components/ui";
import { formatDate, formatDateTime } from "../lib/format";
import { errorInfo } from "../lib/errors";

const accountRoles = ["HR", "REVIEWER", "ADMIN"] as const;
const membershipRoles: MembershipRole[] = ["COMPANY_ADMIN", "ISSUER", "VERIFIER"];

type Feedback = { tone: "success"; text: string } | { tone: "error"; error: unknown } | null;
type ActionState = { isLoading: boolean; error: unknown; refetch: () => unknown };

function TableState({ state, isEmpty, emptyTitle, emptyText, children }: { state: ActionState; isEmpty: boolean; emptyTitle: string; emptyText: string; children: ReactNode }) {
  if (state.isLoading) return <Loading />;
  if (state.error) return <ErrorState error={state.error} retry={() => void state.refetch()} />;
  if (isEmpty) return <EmptyState title={emptyTitle}>{emptyText}</EmptyState>;
  return <>{children}</>;
}

function Metric({ label, query }: { label: string; query: { isLoading: boolean; error: unknown; data?: { total: number }; refetch: () => unknown } }) {
  if (query.error) {
    const info = errorInfo(query.error, `${label} count unavailable.`);
    return <>
      <span className="badge" role="img" aria-label={`${label}: Unavailable`}>{label} <strong>Unavailable</strong></span>
      <span className="metric-error" role="alert">{info.message} {info.action}
        {info.code && <> Code: <code>{info.code}</code></>}
        {info.requestId && <> Request ID: <code>{info.requestId}</code></>}
        <Button className="small" onClick={() => void query.refetch()} aria-label={`Retry ${label} count`}>Retry</Button>
      </span>
    </>;
  }
  const value = query.isLoading ? "Loading…" : String(query.data?.total ?? 0);
  return <span className="badge" role="img" aria-label={`${label}: ${value}`}>{label} <strong>{value}</strong></span>;
}

function CreateUserForm({ companies }: { companies: Company[] }) {
  const queryClient = useQueryClient();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [role, setRole] = useState<(typeof accountRoles)[number]>("HR");
  const [companyId, setCompanyId] = useState("");
  const [membershipRole, setMembershipRole] = useState<MembershipRole>("COMPANY_ADMIN");
  const [feedback, setFeedback] = useState<Feedback>(null);

  const create = useMutation({
    mutationFn: (body: AdminUserInput) => api.createAdminUser(body),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ["admin", "users"] });
      setEmail(""); setPassword(""); setFullName(""); setCompanyId("");
      setFeedback({ tone: "success", text: `Created ${result.email} with the ${result.role} role.` });
    },
    onError: (error) => setFeedback({ tone: "error", error }),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    setFeedback(null);
    const hasCompany = role === "HR" && !!companyId;
    create.mutate({
      email, password, full_name: fullName, role,
      company_id: hasCompany ? companyId : null,
      ...(hasCompany ? { membership_role: membershipRole } : {}),
    });
  }

  return <section className="panel" aria-labelledby="create-user-heading">
    <div className="section-head"><h2 id="create-user-heading">Onboard a user</h2><StatusBadge value="ADMIN ACTION" /></div>
    <p className="muted">Create HR, Reviewer or Admin accounts. HR users can be assigned to a Company.</p>
    {feedback?.tone === "error" ? <ErrorNotice error={feedback.error} fallback="The account could not be created." /> : feedback ? <Notice tone="success">{feedback.text}</Notice> : null}
    <form onSubmit={submit} className="field-grid">
      <Field label="Email" required full><Input type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} required /></Field>
      <Field label="Password" required full hint="At least 12 characters, with a letter and a digit."><Input type="password" autoComplete="new-password" minLength={12} value={password} onChange={(event) => setPassword(event.target.value)} required /></Field>
      <Field label="Full name" required full><Input autoComplete="name" value={fullName} onChange={(event) => setFullName(event.target.value)} required /></Field>
      <Field label="Account role" required><Select value={role} onChange={(event) => setRole(event.target.value as (typeof accountRoles)[number])}>{accountRoles.map((item) => <option key={item} value={item}>{item}</option>)}</Select></Field>
      {role === "HR" && <Field label="Company membership role"><Select value={membershipRole} onChange={(event) => setMembershipRole(event.target.value as MembershipRole)}>{membershipRoles.map((item) => <option key={item} value={item}>{item}</option>)}</Select></Field>}
      {role === "HR" && <Field label="Company" full><Select value={companyId} onChange={(event) => setCompanyId(event.target.value)}><option value="">No company</option>{companies.map((company) => <option key={company.id} value={company.id}>{company.legal_name}</option>)}</Select></Field>}
      <div className="full actions"><Button type="submit" variant="primary" disabled={create.isPending}>{create.isPending ? "Creating…" : "Create user"}</Button></div>
    </form>
  </section>;
}

function CreateCompanyForm({ onCreated }: { onCreated: (company: Company) => void }) {
  const queryClient = useQueryClient();
  const [form, setForm] = useState<CompanyInput>({ legal_name: "" });
  const [feedback, setFeedback] = useState<Feedback>(null);
  const create = useMutation({
    mutationFn: (body: CompanyInput) => api.createCompany(body),
    onSuccess: (company) => {
      queryClient.invalidateQueries({ queryKey: ["admin", "companies"] });
      setForm({ legal_name: "" });
      setFeedback({ tone: "success", text: `Created ${company.legal_name}.` });
      onCreated(company);
    },
    onError: (error) => setFeedback({ tone: "error", error }),
  });

  function update(key: keyof CompanyInput, value: string) {
    setForm((current) => ({ ...current, [key]: value || undefined }));
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    setFeedback(null);
    create.mutate(form);
  }

  return <section className="panel" aria-labelledby="create-company-heading">
    <div className="section-head"><h2 id="create-company-heading">Register a Company</h2><StatusBadge value="ADMIN ACTION" /></div>
    <p className="muted">Legal name is required. Other profile fields can be added later.</p>
    {feedback?.tone === "error" ? <ErrorNotice error={feedback.error} fallback="The Company could not be created." /> : feedback ? <Notice tone="success">{feedback.text}</Notice> : null}
    <form onSubmit={submit} className="field-grid">
      <Field label="Legal name" required full><Input value={form.legal_name ?? ""} onChange={(event) => update("legal_name", event.target.value)} required /></Field>
      <Field label="Brand name"><Input value={form.brand_name ?? ""} onChange={(event) => update("brand_name", event.target.value)} /></Field>
      <Field label="CIN"><Input value={form.cin ?? ""} onChange={(event) => update("cin", event.target.value)} /></Field>
      <Field label="GSTIN"><Input value={form.gstin ?? ""} onChange={(event) => update("gstin", event.target.value)} /></Field>
      <Field label="Registration date"><Input type="date" value={form.registration_date ?? ""} onChange={(event) => update("registration_date", event.target.value)} /></Field>
      <Field label="State"><Input value={form.state ?? ""} onChange={(event) => update("state", event.target.value)} /></Field>
      <Field label="Website" full><Input type="url" value={form.website ?? ""} onChange={(event) => update("website", event.target.value)} /></Field>
      <Field label="Registered address" full><Input value={form.registered_address ?? ""} onChange={(event) => update("registered_address", event.target.value)} /></Field>
      <Field label="Industry class" full><Input value={form.industry_class ?? ""} onChange={(event) => update("industry_class", event.target.value)} /></Field>
      <div className="full actions"><Button type="submit" variant="primary" disabled={create.isPending}>{create.isPending ? "Creating…" : "Create Company"}</Button></div>
    </form>
  </section>;
}

function UsersTable({ companies }: { companies: Company[] }) {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [role, setRole] = useState("");
  const [active, setActive] = useState("");
  const [search, setSearch] = useState("");
  const [actionError, setActionError] = useState<unknown>(null);
  const query = useQuery({
    queryKey: ["admin", "users", { role, active, search }],
    queryFn: () => api.adminUsers({ role: role || undefined, is_active: active ? active === "active" : undefined, search: search || undefined }),
  });
  const update = useMutation({
    mutationFn: (input: { id: string; is_active: boolean }) => api.patchAdminUser(input.id, input.is_active),
    onSuccess: () => { setActionError(""); queryClient.invalidateQueries({ queryKey: ["admin", "users"] }); },
    onError: (error) => setActionError(error),
  });
  const term = search.trim().toLowerCase();
  const rows = (query.data?.items ?? []).filter((item) => !role || item.role === role)
    .filter((item) => !active || item.is_active === (active === "active"))
    .filter((item) => !term || item.email.toLowerCase().includes(term) || item.full_name?.toLowerCase().includes(term));
  const companyName = (id: string | null) => id ? companies.find((company) => company.id === id)?.legal_name ?? id : "No company";

  return <section className="panel" aria-labelledby="accounts-heading">
    <div className="section-head"><h2 id="accounts-heading">Accounts and roles</h2><span className="muted">{query.data?.total ?? 0} total</span></div>
    <div className="toolbar">
      <Input aria-label="Search accounts" placeholder="Search email or name" value={search} onChange={(event) => setSearch(event.target.value)} />
      <Select aria-label="Filter accounts by role" value={role} onChange={(event) => setRole(event.target.value)}><option value="">All roles</option><option value="CANDIDATE">Candidate</option><option value="HR">HR</option><option value="REVIEWER">Reviewer</option><option value="ADMIN">Admin</option></Select>
      <Select aria-label="Filter accounts by state" value={active} onChange={(event) => setActive(event.target.value)}><option value="">All states</option><option value="active">Active</option><option value="inactive">Inactive</option></Select>
    </div>
    {actionError ? <ErrorNotice error={actionError} fallback="The account state could not be changed." /> : null}
    <TableState state={query} isEmpty={rows.length === 0} emptyTitle="No accounts match" emptyText="Change the filters or onboard a new user.">
      <div className="table-wrap"><table><caption className="muted">Platform accounts</caption><thead><tr><th scope="col">User</th><th scope="col">Role</th><th scope="col">Company</th><th scope="col">State</th><th scope="col">Action</th></tr></thead><tbody>
        {rows.map((item) => <tr key={item.id}>
          <td data-label="User"><span className="row-title">{item.full_name || "Not available"}</span><div className="row-meta">{item.email}</div></td>
          <td data-label="Role">{item.role}</td>
          <td data-label="Company">{companyName(item.company_id)}</td>
          <td data-label="State"><StatusBadge value={item.is_active ? "ACTIVE" : "INACTIVE"} /></td>
          <td data-label="Action"><Button className="small" disabled={update.isPending || (item.is_active && item.id === user?.id)} title={item.id === user?.id ? "You cannot deactivate your own account" : undefined} aria-label={`${item.is_active ? "Deactivate" : "Activate"} ${item.email}`} onClick={() => update.mutate({ id: item.id, is_active: !item.is_active })}>{item.is_active ? "Deactivate" : "Activate"}</Button></td>
        </tr>)}
      </tbody></table></div>
    </TableState>
  </section>;
}

function CompaniesPanel({ companies, loading, error, onRetry, selectedId, onSelect }: { companies: Company[]; loading: boolean; error: unknown; onRetry: () => void; selectedId: string; onSelect: (id: string) => void }) {
  const queryClient = useQueryClient();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<MembershipRole>("ISSUER");
  const [feedback, setFeedback] = useState<Feedback>(null);
  const detail = useQuery({ queryKey: ["admin", "company", selectedId], queryFn: () => api.company(selectedId), enabled: !!selectedId });
  const members = useQuery({ queryKey: ["admin", "company", selectedId, "members"], queryFn: () => api.companyMembers(selectedId), enabled: !!selectedId });
  const addMember = useMutation({
    mutationFn: (body: { email: string; role: MembershipRole }) => api.addCompanyMember(selectedId, body),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["admin", "company", selectedId, "members"] }); queryClient.invalidateQueries({ queryKey: ["admin", "companies"] }); setEmail(""); setFeedback({ tone: "success", text: "HR user added to the Company." }); },
    onError: (error) => setFeedback({ tone: "error", error }),
  });
  const updateMember = useMutation({
    mutationFn: (input: { userId: string; body: { role?: MembershipRole; is_active?: boolean } }) => api.patchCompanyMember(selectedId, input.userId, input.body),
    onSuccess: () => { setFeedback({ tone: "success", text: "Membership updated." }); queryClient.invalidateQueries({ queryKey: ["admin", "company", selectedId, "members"] }); queryClient.invalidateQueries({ queryKey: ["admin", "companies"] }); },
    onError: (error) => setFeedback({ tone: "error", error }),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    setFeedback(null);
    addMember.mutate({ email, role });
  }

  return <>
    <section className="panel" aria-labelledby="companies-heading">
      <div className="section-head"><h2 id="companies-heading">Companies</h2><span className="muted">{companies.length} shown</span></div>
      <TableState state={{ isLoading: loading, error, refetch: onRetry }} isEmpty={companies.length === 0} emptyTitle="No Companies registered" emptyText="Register a Company to start onboarding HR users.">
        <div className="table-wrap"><table><caption className="muted">Registered Companies</caption><thead><tr><th scope="col">Company</th><th scope="col">CIN</th><th scope="col">Snapshot</th><th scope="col">Members</th><th scope="col">Action</th></tr></thead><tbody>
          {companies.map((company) => <tr key={company.id}>
            <td data-label="Company"><span className="row-title">{company.legal_name}</span>{company.brand_name && <div className="row-meta">{company.brand_name}</div>}</td>
            <td data-label="CIN">{company.cin ?? "Not available"}</td>
            <td data-label="Snapshot"><StatusBadge value={company.snapshot_status} /></td>
            <td data-label="Members">{company.active_membership_count ?? "—"} active / {company.membership_count ?? "—"} total</td>
            <td data-label="Action"><Button className="small" disabled={selectedId === company.id} aria-label={`View ${company.legal_name}`} onClick={() => onSelect(company.id)}>{selectedId === company.id ? "Viewing" : "View"}</Button></td>
          </tr>)}
        </tbody></table></div>
      </TableState>
    </section>
    {!!selectedId && <section className="panel" aria-labelledby="company-detail-heading">
      <div className="section-head"><h2 id="company-detail-heading">Company profile and members</h2><StatusBadge value={detail.data?.enrollment_status} /></div>
      {feedback?.tone === "error" ? <ErrorNotice error={feedback.error} fallback="The Company membership could not be updated." /> : feedback ? <Notice tone="success">{feedback.text}</Notice> : null}
      {detail.isLoading ? <Loading label="Loading Company profile" /> : detail.error ? <ErrorState error={detail.error} retry={() => void detail.refetch()} /> : detail.data && <>
        <KeyValues rows={[
          ["Legal name", detail.data.legal_name], ["Brand name", detail.data.brand_name], ["CIN", detail.data.cin], ["GSTIN", detail.data.gstin],
          ["Website", detail.data.website], ["Registered address", detail.data.registered_address], ["Registration date", formatDate(detail.data.registration_date)],
          ["State", detail.data.state], ["Industry class", detail.data.industry_class], ["Enrollment", detail.data.enrollment_status],
          ["Snapshot status", detail.data.snapshot_status], ["Snapshot dataset date", formatDate(detail.data.snapshot_dataset_date)],
          ["Snapshot retrieved", formatDateTime(detail.data.snapshot_retrieved_at)],
        ]} />
        {detail.data.snapshot_caveat && <p className="muted small">{detail.data.snapshot_caveat}</p>}
      </>}
      <h3>Add an HR user</h3>
      <form onSubmit={submit} className="field-grid">
        <Field label="HR email" required><Input type="email" value={email} onChange={(event) => setEmail(event.target.value)} required /></Field>
        <Field label="Company role" required><Select value={role} onChange={(event) => setRole(event.target.value as MembershipRole)}>{membershipRoles.map((item) => <option key={item} value={item}>{item}</option>)}</Select></Field>
        <div className="full actions"><Button type="submit" variant="primary" disabled={addMember.isPending}>{addMember.isPending ? "Adding…" : "Add member"}</Button></div>
      </form>
      <h3>Members</h3>
      <TableState state={members} isEmpty={!members.data?.items.length} emptyTitle="No members yet" emptyText="Add an existing HR user to this Company.">
        <div className="table-wrap"><table><caption className="muted">Company members</caption><thead><tr><th scope="col">User</th><th scope="col">Role</th><th scope="col">State</th><th scope="col">Action</th></tr></thead><tbody>
          {members.data?.items.map((member) => <tr key={member.user_id}>
            <td data-label="User"><span className="row-title">{member.full_name || "Not available"}</span><div className="row-meta">{member.email}</div></td>
            <td data-label="Role"><Select aria-label={`Company role for ${member.email}`} value={member.role} disabled={updateMember.isPending} onChange={(event) => updateMember.mutate({ userId: member.user_id, body: { role: event.target.value as MembershipRole } })}>{membershipRoles.map((item) => <option key={item} value={item}>{item}</option>)}</Select></td>
            <td data-label="State"><StatusBadge value={member.is_active ? "ACTIVE" : "INACTIVE"} /></td>
            <td data-label="Action"><Button className="small" disabled={updateMember.isPending} aria-label={`${member.is_active ? "Deactivate" : "Activate"} membership for ${member.email}`} onClick={() => updateMember.mutate({ userId: member.user_id, body: { is_active: !member.is_active } })}>{member.is_active ? "Deactivate" : "Activate"}</Button></td>
          </tr>)}
        </tbody></table></div>
      </TableState>
    </section>}
  </>;
}

export function AdminDashboardPage() {
  const companiesQuery = useQuery({ queryKey: ["admin", "companies"], queryFn: () => api.companies() });
  const [selectedCompanyId, setSelectedCompanyId] = useState("");
  const usersSummary = useQuery({ queryKey: ["admin", "users", "summary"], queryFn: () => api.adminUsers({ limit: 1 }) });
  const companiesSummary = useQuery({ queryKey: ["admin", "companies", "summary"], queryFn: () => api.companies({ limit: 1 }) });
  const pendingReviews = useQuery({ queryKey: ["admin", "reviews", "pending"], queryFn: () => api.reviews({ state: "OPEN", limit: 1 }) });
  const companies = companiesQuery.data?.items ?? [];
  const selectedId = selectedCompanyId || companies[0]?.id || "";

  return <>
    <PageHead title="Admin dashboard" description="Manage platform access and Company membership. Every change is recorded in the Audit Log." actions={<><Link className="btn" to="/reviewer/cases">Review queue</Link><Link className="btn" to="/admin/audit">Audit Log</Link></>} />
    <div className="summary-strip" role="group" aria-label="Platform summary"><Metric label="Users" query={usersSummary} /><Metric label="Companies" query={companiesSummary} /><Metric label="Pending reviews" query={pendingReviews} /></div>
    <div className="admin-columns"><CreateUserForm companies={companies} /><CreateCompanyForm onCreated={(company) => setSelectedCompanyId(company.id)} /></div>
    <UsersTable companies={companies} />
    <CompaniesPanel companies={companies} loading={companiesQuery.isLoading} error={companiesQuery.error} onRetry={() => void companiesQuery.refetch()} selectedId={selectedId} onSelect={setSelectedCompanyId} />
  </>;
}
