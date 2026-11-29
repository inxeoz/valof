import { useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/endpoints";
import { ErrorState, KeyValues, Loading, PageHead, StatusBadge } from "../components/ui";
import { fieldLabel, formatDateTime } from "../lib/format";

export function ReviewerOfferPage() {
  const { id = "" } = useParams();
  const offer = useQuery({ queryKey: ["offer", id], queryFn: () => api.offer(id) });
  const evidence = useQuery({ queryKey: ["evidence", id], queryFn: () => api.evidence(id) });
  if (offer.isLoading || evidence.isLoading) return <Loading label="Loading Offer and Evidence" />;
  if (offer.error || evidence.error) return <ErrorState error={offer.error ?? evidence.error} retry={() => { void offer.refetch(); void evidence.refetch(); }} />;
  return <><PageHead title={`${offer.data?.company_name} · ${offer.data?.job_title}`} description={offer.data?.offer_trust_id} /><div className="summary-strip"><StatusBadge value={offer.data?.authenticity_status} /><StatusBadge value={offer.data?.lifecycle_status} /></div><section className="panel"><h2>Submitted fields</h2>{offer.data && <KeyValues rows={offer.data.visible_fields.map((name) => [fieldLabel(name), String(offer.data?.fields[name] ?? "Not available")])} />}</section><section className="panel"><h2>Evidence</h2>{evidence.data?.items.map((item) => <div className="history-row" key={item.id}><strong>{fieldLabel(item.field)} · {item.result}</strong><p>{item.summary}</p><small>{item.source_type} · {formatDateTime(item.retrieved_at)}</small><p className="muted">Limitation: {item.limitation || "Not available"}</p></div>)}</section></>;
}
