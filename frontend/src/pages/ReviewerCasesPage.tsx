import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/endpoints";
import { EmptyState, ErrorState, Loading, PageHead, StatusBadge } from "../components/ui";

export function ReviewerCasesPage() {
  const reviews = useQuery({ queryKey: ["reviews"], queryFn: () => api.reviews() });
  const cases = useQuery({ queryKey: ["fraud-cases"], queryFn: () => api.fraudCases() });
  return <>
    <PageHead title="Review queue" description="Resolve conflicting Evidence. No score makes the decision for you." />
    <section className="panel">
      <h2>Review Flags</h2>
      {reviews.isLoading ? <Loading /> : reviews.error ? <ErrorState title="Review Flags could not be loaded" error={reviews.error} retry={() => void reviews.refetch()} /> : reviews.data?.items.length ? <div className="table-wrap"><table>
        <thead><tr><th scope="col">Offer</th><th scope="col">Reason</th><th scope="col">Authenticity</th><th scope="col">State</th><th scope="col">Action</th></tr></thead>
        <tbody>{reviews.data.items.map((item) => <tr key={item.id}>
          <td data-label="Offer">{item.offer_trust_id || item.offer_id || "Not available"}</td>
          <td data-label="Reason">{item.reason_code.replaceAll("_", " ")}<div className="row-meta">{item.detail || "Not available"}</div></td>
          <td data-label="Authenticity"><StatusBadge value={item.current_statuses?.authenticity} /></td>
          <td data-label="State"><StatusBadge value={item.state} /></td>
          <td data-label="Action"><Link to={`/reviewer/cases/review/${item.id}`}>Review</Link></td>
        </tr>)}</tbody>
      </table></div> : <EmptyState title="No Review Flags">Conflicts that require a human decision will appear here.</EmptyState>}
    </section>
    <section className="panel">
      <h2>Fraud cases</h2>
      {cases.isLoading ? <Loading /> : cases.error ? <ErrorState title="Fraud cases could not be loaded" error={cases.error} retry={() => void cases.refetch()} /> : cases.data?.items.length ? <div className="table-wrap"><table>
        <thead><tr><th scope="col">Case</th><th scope="col">Subject</th><th scope="col">Finding</th><th scope="col">State</th><th scope="col">Action</th></tr></thead>
        <tbody>{cases.data.items.map((item) => <tr key={item.id}>
          <td data-label="Case">{item.case_id || item.id}</td>
          <td data-label="Subject">{item.subject_type}{item.subject_id ? <div className="row-meta">{item.subject_id}</div> : null}</td>
          <td data-label="Finding">{item.finding || "Not available"}</td>
          <td data-label="State"><StatusBadge value={item.state} /></td>
          <td data-label="Action"><Link to={`/reviewer/cases/${item.id}`}>Open case</Link></td>
        </tr>)}</tbody>
      </table></div> : <EmptyState title="No fraud cases">Escalated Review Flags will appear here.</EmptyState>}
    </section>
  </>;
}
