import { apiRequest, listRequest } from "./client";
import type { AdminUser, AdminUserInput, AdminUserResult, AuditLog, Company, CompanyInput, CompanyMember, CompanyOfferInput, CompanyContactConsent, Consent, ConsentGrant, EvidenceItem, FraudCase, FraudReport, MembershipRole, NotificationItem, OfferDetail, OfferFields, OfferSummary, Page, Passport, ReviewFlag, StructuredOffer, VerificationRequest, VerificationRequestSummary } from "./types";

export interface StructuredResult { offer_id: string; offer_trust_id: string; authenticity_status: string; lifecycle_status: string; processing_status: string; job_id: string }
export interface CompanyOfferResult { offer_id: string; offer_trust_id: string; issuance_record_id: string; version_no: number; issued_at: string }
export interface ProcessingJob { job_id: string; job_type: string; state: string; attempts: number; max_attempts: number; offer_id?: string; extracted_fields?: { field_name: string; value_text: string | null; source_page?: number | null; confidence?: number | null; model_name?: string | null }[]; model_used?: string | null; error?: { code: string; message: string; source?: string; action?: string; job_id?: string; request_id?: string } | null; created_at: string; finished_at?: string | null }
export interface IngestQuote { quote_id: string; estimated_pages: number; credits: number; currency: string; expires_at: string }
export interface IngestResult { document_id: string; quote_id: string; quote_credits: number; offer_id: string | null; job_id: string; processing_status: string; extracted_fields?: OfferFields; model_used?: string }
export interface VerificationResult { request_id: string; state: string; expires_at: string; offer_trust_id: string }

export const api = {
  adminUsers: (query?: Record<string, string | number | boolean | undefined>) => listRequest<AdminUser>("/admin/users", query),
  createAdminUser: (body: AdminUserInput) => apiRequest<AdminUserResult>("/admin/users", { method: "POST", body }),
  patchAdminUser: (id: string, is_active: boolean) => apiRequest<{ user_id: string; is_active: boolean }>(`/admin/users/${id}`, { method: "PATCH", body: { is_active } }),
  companies: (query?: Record<string, string | number | boolean | undefined>) => listRequest<Company>("/companies", query),
  company: (id: string) => apiRequest<Company>(`/companies/${id}`),
  createCompany: (body: CompanyInput) => apiRequest<Company>("/companies", { method: "POST", body }),
  companyMembers: (id: string) => listRequest<CompanyMember>(`/companies/${id}/members`),
  addCompanyMember: (id: string, body: { email: string; role: MembershipRole }) => apiRequest<CompanyMember>(`/companies/${id}/members`, { method: "POST", body }),
  patchCompanyMember: (id: string, userId: string, body: { role?: MembershipRole; is_active?: boolean }) => apiRequest<CompanyMember>(`/companies/${id}/members/${userId}`, { method: "PATCH", body }),
  notifications: () => listRequest<NotificationItem>("/notifications"),
  setNotificationRead: (id: string, read: boolean) => apiRequest<NotificationItem>(`/notifications/${id}/read`, { method: "PATCH", body: { read } }),
  offers: (query?: Record<string, string | number | undefined>) => listRequest<OfferSummary>("/offers", query),
  offer: (id: string) => apiRequest<OfferDetail>(`/offers/${id}`),
  passport: (id: string) => apiRequest<Passport>(`/offers/${id}/verification`),
  evidence: (id: string) => listRequest<EvidenceItem>(`/offers/${id}/evidence`),
  submitOffer: (body: StructuredOffer) => apiRequest<StructuredResult>("/offers/structured", { method: "POST", body }),
  lifecycle: (id: string, lifecycle_status: string, reason: string) => apiRequest(`/offers/${id}/lifecycle`, { method: "POST", body: { lifecycle_status, reason } }),
  reportOffer: (id: string, allegation: string) => apiRequest<FraudReport>(`/offers/${id}/fraud-report`, { method: "POST", body: { subject_type: "OFFER", subject_id: id, allegation, evidence_ids: [] } }),
  submitReport: (body: { subject_type: "CANDIDATE" | "HR_USER" | "COMPANY" | "OFFER"; subject_id: string; allegation: string }) => apiRequest<FraudReport>("/fraud-reports", { method: "POST", body: { ...body, evidence_ids: [] } }),
  reports: () => listRequest<FraudReport>("/fraud-reports/mine"),
  audit: (companyId = "") => listRequest<AuditLog>(companyId ? `/companies/${companyId}/audit-logs` : "/admin/audit-logs"),
  myAudit: () => listRequest<AuditLog>("/me/audit-logs"),
  consents: () => listRequest<Consent>("/consents/inbox"),
  consent: (id: string) => apiRequest<Consent>(`/consents/${id}`),
  consentDecision: (id: string, decision: "APPROVED" | "DENIED", approved_fields: string[], reason?: string) => apiRequest(`/consents/${id}/decision`, { method: "POST", body: { decision, approved_fields, reason: reason ?? null } }),
  revokeConsent: (id: string, reason: string) => apiRequest(`/consents/${id}/revoke`, { method: "POST", body: { reason } }),
  companyOffers: (companyId: string) => listRequest<OfferSummary>(`/companies/${companyId}/offers`),
  issueOffer: (companyId: string, body: CompanyOfferInput) => apiRequest<CompanyOfferResult>(`/companies/${companyId}/offers`, { method: "POST", body }),
  verificationRequests: (query?: Record<string, string | undefined>) => listRequest<VerificationRequestSummary>("/verification-requests", query),
  verificationRequest: (id: string) => apiRequest<VerificationRequest>(`/verification-requests/${id}`),
  respondVerification: (id: string, outcome: string, confirmed_fields: string[], reason: string) => apiRequest(`/verification-requests/${id}/respond`, { method: "POST", body: { outcome, confirmed_fields, reason } }),
  createOfferConsent: (offerId: string, requested_fields: string[], expires_at: string) => apiRequest<CompanyContactConsent>(`/offers/${offerId}/consents`, { method: "POST", body: { purpose: "COMPANY_CONTACT", requested_fields, expires_at } }),
  requestVerification: (offerId: string, body: { consent_id: string; company_id: string | null; recipient_email?: string; requested_fields: string[]; purpose: string }) => apiRequest<VerificationResult>(`/offers/${offerId}/verification-request`, { method: "POST", body }),
  consentGrants: (companyId: string) => listRequest<ConsentGrant>(`/companies/${companyId}/consent-grants`),
  requestConsent: (body: { offer_trust_id: string; purpose: string; requested_fields: string[]; expires_at: string }) => apiRequest<{ consent_id: string; state: string; expires_at: string }>("/consent-requests", { method: "POST", body }),
  reviews: (query?: Record<string, string | number | undefined>) => listRequest<ReviewFlag>("/reviews", query),
  reviewDecision: (id: string, decision: string, reason: string) => apiRequest(`/reviews/${id}/decision`, { method: "POST", body: { decision, reason } }),
  fraudCases: () => listRequest<FraudCase>("/fraud-cases"),
  fraudCase: (id: string) => apiRequest<FraudCase>(`/fraud-cases/${id}`),
  fraudDecision: (id: string, decision: string, reason: string) => apiRequest(`/fraud-cases/${id}/decision`, { method: "POST", body: { decision, reason } }),
  appeal: (id: string, grounds: string, evidenceIds: string[]) => apiRequest(`/fraud-cases/${id}/appeal`, { method: "POST", body: { grounds, evidence_ids: evidenceIds } }),
  ingestQuote: (body: { mime_type: string; size_bytes: number; page_count: number; analysis_consent_id?: string }) => apiRequest<IngestQuote>("/offers/ingest/quote", { method: "POST", body }),
  ingest: (body: FormData) => apiRequest<IngestResult>("/offers/ingest", { method: "POST", body }),
  job: (id: string) => apiRequest<ProcessingJob>(`/processing-jobs/${id}`),
};

export function offerFieldsFromDetail(offer: OfferDetail): StructuredOffer {
  const f = offer.fields;
  return {
    company_legal_name: String(f.company_legal_name ?? ""), candidate_full_name: String(f.candidate_full_name ?? ""),
    job_title: String(f.job_title ?? ""), currency: String(f.currency ?? "INR"), issue_date: String(f.issue_date ?? ""),
    cin: f.cin as string | undefined, website: f.website as string | undefined, gstin: f.gstin as string | undefined,
    hr_email: f.hr_email as string | undefined, department: f.department as string | undefined,
    employment_type: f.employment_type as string | undefined, work_mode: f.work_mode as string | undefined,
    ctc_paise: f.ctc_paise as number | undefined, fixed_paise: f.fixed_paise as number | undefined,
    variable_paise: f.variable_paise as number | undefined, joining_bonus_paise: f.joining_bonus_paise as number | undefined,
    other_components_paise: f.other_components_paise as number | undefined,
    acceptance_deadline: f.acceptance_deadline as string | undefined, joining_date: f.joining_date as string | undefined,
  };
}

export type OfferPage = Page<OfferSummary>;
export type OfferFieldMap = OfferFields;
