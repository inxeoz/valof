import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/endpoints";
import { useAuth } from "../auth/useAuth";
import { EmptyState, ErrorState, Loading, PageHead, StatusBadge } from "../components/ui";
import { fieldLabel, formatDate } from "../lib/format";

export function VerificationRequestsPage() {
  const { user } = useAuth();
  const query = useQuery({ queryKey: ["verification-requests", user?.company_id], queryFn: () => api.verificationRequests() });
  return <><PageHead title="Verification requests" description="Confirm only fields that match your official issuance record." />{query.isLoading ? <Loading /> : query.error ? <ErrorState error={query.error} retry={() => void query.refetch()} /> : query.data?.items.length ? <div className="table-wrap"><table><thead><tr><th>Candidate / role</th><th>Fields</th><th>Expires</th><th>State</th><th>Action</th></tr></thead><tbody>{query.data.items.map((item) => <tr key={item.id}><td>{item.candidate_name}<div className="row-meta">{item.job_title} · {item.offer_trust_id}</div></td><td>{item.requested_fields.map(fieldLabel).join(", ")}</td><td>{formatDate(item.expires_at)}</td><td><StatusBadge value={item.state} /></td><td><Link to={`/hr/verification-requests/${item.id}`}>Review</Link></td></tr>)}</tbody></table></div> : <EmptyState title="No verification requests">New Candidate requests will appear here.</EmptyState>}</>;
}
