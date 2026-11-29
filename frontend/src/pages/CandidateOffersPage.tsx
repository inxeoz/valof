import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/endpoints";
import { useAuth } from "../auth/useAuth";
import { EmptyState, ErrorState, Input, Loading, PageHead, Select, StatusBadge } from "../components/ui";
import { formatDate } from "../lib/format";

export function CandidateOffersPage() {
  const { user } = useAuth();
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const query = useQuery({ queryKey: ["offers", "candidate", user?.id, status, search], queryFn: () => api.offers({ authenticity_status: status || undefined, search: search || undefined }), enabled: !!user });
  return <><PageHead title="Offers" description="Your submitted offers and the next action for each one." actions={<Link className="btn primary" to="/candidate/offers/new">+ Submit offer</Link>} /><div className="toolbar"><Input aria-label="Search company or OfferTrust ID" placeholder="Search company or OfferTrust ID" value={search} onChange={(e) => setSearch(e.target.value)} /><Select aria-label="Filter status" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All statuses</option><option value="PENDING_VERIFICATION">Pending verification</option><option value="VERIFIED">Verified</option><option value="REJECTED">Rejected</option><option value="UNVERIFIABLE">Unverifiable</option></Select></div>{query.isLoading ? <Loading /> : query.error ? <ErrorState error={query.error} retry={() => void query.refetch()} /> : query.data?.items.length ? <div className="table-wrap"><table><thead><tr><th scope="col">Status</th><th scope="col">Company / role</th><th scope="col">Submitted</th><th scope="col">Next action</th></tr></thead><tbody>{query.data.items.map((offer) => <tr key={offer.offer_id}><td data-label="Status"><StatusBadge value={offer.authenticity_status} /></td><td data-label="Company / role"><Link className="row-title" to={`/candidate/offers/${offer.offer_id}`}>{offer.company_name} · {offer.job_title}</Link><div className="row-meta">{offer.offer_trust_id}</div></td><td data-label="Submitted">{formatDate(offer.submitted_at)}</td><td data-label="Next action"><Link to={`/candidate/offers/${offer.offer_id}`}>{offer.next_action || "View passport"}</Link></td></tr>)}</tbody></table></div> : <EmptyState title="No offers yet" action={<Link className="btn primary" to="/candidate/offers/new">Submit your first offer</Link>}>Enter the offer details to start verification.</EmptyState>}</>;
}
