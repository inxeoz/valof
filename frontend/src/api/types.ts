export type Role = "CANDIDATE" | "HR" | "REVIEWER" | "ADMIN";

export interface AdminUser {
  id: string;
  email: string;
  role: Role;
  full_name: string;
  company_id: string | null;
  is_active: boolean;
  email_verified_at?: string | null;
  created_at?: string;
}

export interface AdminUserResult {
  user_id: string;
  email: string;
  role: Role;
  company_id: string | null;
  created_at: string;
  email_verified_at?: string | null;
  membership_role?: MembershipRole | null;
}

export interface AdminUserInput {
  email: string;
  password: string;
  full_name: string;
  role: "HR" | "REVIEWER" | "ADMIN";
  company_id?: string | null;
  membership_role?: MembershipRole;
}

export type MembershipRole = "COMPANY_ADMIN" | "ISSUER" | "VERIFIER";

export interface Company {
  id: string;
  legal_name: string;
  brand_name?: string | null;
  cin?: string | null;
  gstin?: string | null;
  website?: string | null;
  registered_address?: string | null;
  registration_date?: string | null;
  state?: string | null;
  industry_class?: string | null;
  enrollment_status?: string;
  snapshot_status?: string;
  snapshot_dataset_date?: string | null;
  snapshot_retrieved_at?: string | null;
  created_at?: string;
  snapshot_caveat?: string;
  membership_count?: number;
  active_membership_count?: number;
}

export interface CompanyInput {
  legal_name: string;
  brand_name?: string;
  cin?: string;
  gstin?: string;
  website?: string;
  registered_address?: string;
  registration_date?: string;
  state?: string;
  industry_class?: string;
}

export interface CompanyMember {
  user_id: string;
  email: string;
  full_name?: string;
  role: MembershipRole;
  is_active: boolean;
}

export interface SessionUser {
  id: string;
  email: string;
  role: Role;
  full_name: string;
  company_id: string | null;
  memberships: { company_id: string; role: string; is_active: boolean }[];
  is_active: boolean;
}

export interface LoginResponse {
  user_id: string;
  email: string;
  role: Role;
  company_id: string | null;
  memberships: SessionUser["memberships"];
  workspace: string;
}

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface OfferSummary {
  offer_id: string;
  offer_trust_id: string;
  company_name: string;
  candidate_name?: string;
  job_title: string;
  authenticity_status: string;
  lifecycle_status: string;
  processing_status: string;
  submitted_at?: string;
  issued_at?: string;
  next_action?: string;
  review_flag_count?: number;
}

export interface OfferFields {
  company_legal_name?: string;
  cin?: string;
  website?: string;
  gstin?: string;
  hr_email?: string;
  candidate_full_name?: string;
  candidate_email?: string;
  job_title?: string;
  department?: string;
  employment_type?: string;
  work_mode?: string;
  currency?: string;
  ctc_paise?: number;
  fixed_paise?: number;
  variable_paise?: number;
  joining_bonus_paise?: number;
  other_components_paise?: number;
  issue_date?: string;
  acceptance_deadline?: string;
  joining_date?: string;
  [key: string]: string | number | null | undefined;
}

export interface OfferDetail extends OfferSummary {
  fields: OfferFields;
  visible_fields: string[];
  compensation_visible: boolean;
  compensation_basis?: { consent_id: string; expires_at: string } | null;
  review_flags?: unknown[];
}

export interface Passport {
  offer_trust_id: string;
  authenticity: { status: string; reason_code: string; explanation: string };
  lifecycle: { status: string };
  processing: { status: string };
  verified: { field: string; statement: string; source: string; observed_at?: string }[];
  not_verified: { field: string; statement: string; source: string; observed_at?: string }[];
  evidence: { field: string; submitted_value: string | number | null; result: string; source: string; observed_at?: string; limitation?: string }[];
  limitations: string[];
}

export interface EvidenceItem {
  id: string;
  field: string;
  source_type: string;
  source_ref?: string;
  retrieved_at?: string;
  snapshot_at?: string;
  result: string;
  summary: string;
  limitation?: string;
  model_name?: string;
}

export interface Consent {
  consent_id: string;
  requester_name: string;
  company_name: string;
  purpose: string;
  requested_fields: string[];
  approved_fields?: string[];
  expires_at: string;
  state: string;
  reason?: string | null;
}

export interface VerificationRequest {
  id: string;
  request_id?: string;
  offer_trust_id: string;
  requested_fields: string[];
  confirmed_fields?: string[];
  expires_at: string;
  state: string;
  purpose?: string;
  response_reason?: string | null;
  responded_at?: string | null;
}

export interface ReviewFlag {
  id: string;
  offer_id?: string;
  offer_trust_id?: string;
  reason_code: string;
  detail?: string;
  state: string;
  assignee?: string | null;
  assignee_user_id?: string | null;
  current_statuses?: { authenticity?: string; lifecycle?: string };
  created_at?: string;
}

export interface FraudReport {
  report_id: string;
  id?: string;
  offer_id?: string;
  subject_type: string;
  subject_id?: string;
  state: string;
  created_at: string;
}

export interface VerificationRequestSummary extends VerificationRequest {
  candidate_name: string;
  job_title: string;
}

export interface CompanyContactConsent {
  consent_id: string;
  id: string;
  state: string;
  approved_fields: string[];
  expires_at: string;
  grant_id: string | null;
}

export interface FraudCase {
  id: string;
  case_id?: string;
  state: string;
  subject_type: string;
  subject_id?: string;
  finding?: string;
  reason?: string;
  appeal_state?: string;
  appeal?: { appeal_id: string; state: string; grounds: string; decision_reason?: string | null } | null;
  evidence_ids?: string[];
  decision_history?: { decision: string; reason: string; decided_at?: string }[];
  assigned_reviewer_user_id?: string | null;
  assigned_reviewer?: string | null;
}

export interface AuditLog {
  id: string;
  actor: { user_id: string | null; full_name: string | null; role: string };
  action: string;
  subject_type: string;
  subject_id: string;
  reason?: string;
  occurred_at: string;
  request_id: string;
}

export interface StructuredOffer {
  company_legal_name: string;
  company_id?: string | null;
  cin?: string;
  website?: string;
  gstin?: string;
  hr_email?: string;
  candidate_full_name: string;
  job_title: string;
  department?: string;
  employment_type?: string;
  work_mode?: string;
  currency: string;
  ctc_paise?: number;
  fixed_paise?: number;
  variable_paise?: number;
  joining_bonus_paise?: number;
  other_components_paise?: number;
  issue_date: string;
  acceptance_deadline?: string;
  joining_date?: string;
  document_id?: string | null;
  analysis_consent_id?: string | null;
}

export interface CompanyOfferInput {
  candidate_email: string;
  job_title: string;
  department?: string;
  currency: string;
  ctc_paise?: number;
  fixed_paise?: number;
  variable_paise?: number;
  joining_bonus_paise?: number;
  other_components_paise?: number;
  issue_date: string;
  acceptance_deadline?: string;
  joining_date?: string;
  issuer_name: string;
}

export interface ConsentGrant {
  grant_id: string;
  candidate_name: string;
  fields: string[];
  purpose: string;
  expires_at: string;
}

export interface NotificationItem {
  id: string;
  title: string;
  body: string;
  link: string;
  event_type: string;
  subject_id: string;
  read: boolean;
  created_at: string;
}
