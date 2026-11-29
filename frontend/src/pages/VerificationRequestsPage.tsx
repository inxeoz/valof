import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/endpoints";
import { useAuth } from "../auth/useAuth";
import { EmptyState, ErrorState, Loading, PageHead, StatusBadge } from "../components/ui";
import { fieldLabel, formatDate } from "../lib/format";

export function VerificationRequestsPage() {
  const { user } = useAuth();
  const query = useQuery({ queryKey: ["verification-requests", user?.company_id], queryFn: () => api.verificationRequests() });
  return <><PageHead title="Verification requests" description="Confirm only fields that match your official issuance record." />{query.isLoading ? <Loading /> : query.error ? <ErrorState error={query.error} retry={() => void query.refetch()} /> : query.data?.items.length ? <div className="table-wrap"><table><thead><tr><th scope="col">Candidate / role</th><th scope="col">Fields</th><th scope="col">Expires</th><th scope="col">State</th><th scope="col">Action</th></tr></thead><tbody>{query.data.items.map((item) => <tr key={item.id}><td data-label="Candidate / role">{item.candidate_name}<div className="row-meta">{item.job_title} · {item.offer_trust_id}</div></td><td data-label="Fields">{item.requested_fields.map(fieldLabel).join(", ")}</td><td data-label="Expires">{formatDate(item.expires_at)}</td><td data-label="State"><StatusBadge value={item.state} /></td><td data-label="Action"><Link to={`/hr/verification-requests/${item.id}`}>Review</Link></td></tr>)}</tbody></table></div> : <EmptyState title="No verification requests">New Candidate requests will appear here.</EmptyState>}</>;
}
