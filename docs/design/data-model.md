# OfferTrust data model

## Entity map

```mermaid
erDiagram
    users ||--o| candidate_profiles : has
    users ||--o{ company_memberships : holds
    companies ||--o{ company_memberships : includes
    candidates ||--o{ offers : owns
    companies ||--o{ offers : issues
    offers ||--o{ offer_versions : contains
    offers ||--o{ offer_documents : includes
    offers ||--o{ offer_extracted_fields : contains
    offers ||--o{ issuance_records : matched_by
    offers ||--o{ verification_checks : receives
    verification_checks ||--o{ verification_evidence : supported_by
    offers ||--o{ verification_requests : requests
    offers ||--o{ consents : governed_by
    offers ||--o{ fraud_reports : reported_in
    fraud_reports ||--o| fraud_cases : becomes
    fraud_cases ||--o{ appeals : receives
    users ||--o{ audit_logs : performs
```

## Core records

- `users`: email, password hash, active state, role.
- `candidate_profiles`: user ID, full name, verified email, optional contact details.
- `companies`: legal name, brand name, CIN, registered address, status and source metadata.
- `company_memberships`: user ID, Company ID, role, active state.
- `offers`: Candidate, Company, OfferTrust ID, authenticity, lifecycle and processing statuses.
- `offer_versions`: field values and reasons for revisions.
- `offer_documents`: private storage key, SHA-256, MIME type, page count and ingestion state.
- `offer_extracted_fields`: field name, value, source text, page, confidence and extraction method.
- `issuance_records`: official Offer fields created by authorized HR, with version and issuer.
- `verification_checks`: check code, result, expected and observed values, explanation.
- `verification_evidence`: source, source record ID, retrieved time, snapshot time and raw response reference.
- `verification_requests`: recipient source, Consent reference, requested fields, response and expiry.
- `consents`: purpose, field set, expiry and revocation time.
- `compensation_sharing_grants`: requesting HR User, approved fields, purpose and expiry.
- `fraud_reports`, `fraud_cases`, `appeals`: allegation, Evidence, review, reason and history.
- `audit_logs`: actor, action, subject, timestamp and reason.

## Status fields

An Offer has three independent fields:

- `authenticity_status`
- `lifecycle_status`
- `processing_status`

Review flags are separate records and do not replace these fields.

## Evidence record

Every check stores the source, observed value, checked time, explanation and a reference to preserved Evidence where allowed. GOVAPI evidence also stores the dataset metadata date. LLM output stores the model name, schema version and raw response reference, but it is not a verification authority.
