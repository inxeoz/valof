import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/endpoints";
import { useAuth } from "../auth/useAuth";
import { EmptyState, ErrorState, Loading, PageHead, StatusBadge } from "../components/ui";
import { fieldLabel, formatDate } from "../lib/format";

export function ConsentInboxPage() {
  const { user } = useAuth();
  const query = useQuery({ queryKey: ["consents", user?.id], queryFn: () => api.consents() });
  return <><PageHead title="Consent inbox" description="Choose exactly which fields a requester may see. Nothing is shared by default." />{query.isLoading ? <Loading /> : query.error ? <ErrorState error={query.error} retry={() => void query.refetch()} /> : query.data?.items.length ? <div className="table-wrap"><table><thead><tr><th scope="col">Requester / company</th><th scope="col">Fields requested</th><th scope="col">Expires</th><th scope="col">State</th><th scope="col">Action</th></tr></thead><tbody>{query.data.items.map((item) => <tr key={item.consent_id}><td data-label="Requester">{item.requester_name}<div className="row-meta">{item.company_name}</div></td><td data-label="Fields">{item.requested_fields.map(fieldLabel).join(", ")}<div className="row-meta">{item.purpose.replaceAll("_", " ")}</div></td><td data-label="Expires">{formatDate(item.expires_at)}</td><td data-label="State"><StatusBadge value={item.state} /></td><td data-label="Action"><Link to={`/candidate/consents/${item.consent_id}`}>{item.state === "REQUESTED" ? "Review" : "View decision"}</Link></td></tr>)}</tbody></table></div> : <EmptyState title="No Consent requests">Company requests to see selected fields will appear here.</EmptyState>}</>;
}
