import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/endpoints";
import { useAuth } from "../auth/useAuth";
import { EmptyState, ErrorState, Input, Loading, PageHead } from "../components/ui";
import { formatDateTime } from "../lib/format";

export function AuditPage() {
  const { user } = useAuth();
  const [action, setAction] = useState("");
  const query = useQuery({ queryKey: ["audit", user?.role, user?.company_id, action], queryFn: () => user?.role === "CANDIDATE" ? api.myAudit() : user?.role === "HR" ? api.audit(user.company_id ?? "") : api.audit(), enabled: !!user && (user.role !== "HR" || !!user.company_id) });
  return <><PageHead title={user?.role === "ADMIN" ? "Audit Log" : "Your consequential actions"} description="Audit rows record who did what, to which subject, and why." /><div className="toolbar"><Input aria-label="Filter action" placeholder="Filter action" value={action} onChange={(e) => setAction(e.target.value)} /></div>{query.isLoading ? <Loading /> : query.error ? <ErrorState error={query.error} retry={() => void query.refetch()} /> : query.data?.items.length ? <div className="table-wrap"><table><thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Subject</th><th>Reason</th></tr></thead><tbody>{query.data.items.filter((item) => !action || item.action.toLowerCase().includes(action.toLowerCase())).map((item) => <tr key={item.id}><td>{formatDateTime(item.occurred_at)}</td><td>{item.actor.full_name || item.actor.user_id || "System"}<div className="row-meta">{item.actor.role}</div></td><td>{item.action}</td><td>{item.subject_type}<div className="row-meta">{item.subject_id}</div></td><td>{item.reason || "Not available"}</td></tr>)}</tbody></table></div> : <EmptyState title="No audit rows">Consequential actions will appear here after they are recorded.</EmptyState>}</>;
}
