# OfferTrust design specification

## Scope

Build one working vertical slice with two demo paths: an Enrolled Company Offer that reaches `VERIFIED`, and a Non-Enrolled Company Offer that reaches `PENDING_VERIFICATION` until Company Confirmation arrives. A Verification Passport and Audit Log are part of both paths.

Out of scope: blockchain, custom fraud ML, ATS integrations, broad scraping, automatic blacklisting, public registry search, resume parsing and business-model logic.

## Roles and login

Candidate self-registration and HR login are required. An HR User belongs to one Company and has a role such as company admin, issuer or verifier. A Reviewer is separate from Company HR roles. The backend enforces all ownership checks; hiding UI controls is not authorization.

Supabase Auth owns passwords and user identity. FastAPI issues signed HttpOnly app cookies with CSRF protection. Failed login responses use generic errors.

## Submission paths

1. **Structured entry**: Candidate or HR enters Offer fields in a form. This is the primary demo path and the fallback when ingestion is unavailable.
2. **ADAPI ingestion**: For uploaded PDFs or supported documents, the backend uploads the file to Adaption, requests a preprocessing quote and starts per-document extraction. The extracted content is mapped to the Offer schema.

There is no in-house OCR pipeline. ADAPI credit usage is shown before extraction. If credits or extraction fail, the user can use structured entry without inventing extracted values.

## Extraction and verification matrix

Check result vocabulary: `NOT_CHECKED`, `PASSED`, `FAILED`, `PARTIALLY_MATCHED`, `PENDING_EXTERNAL_CONFIRMATION`, `NOT_AVAILABLE`, `NOT_APPLICABLE`.

| Field or check | Input | Independent evidence | Authority for verification |
| --- | --- | --- | --- |
| Legal company name, CIN | Structured entry or ADAPI | GOVAPI snapshot match | Company profile or Company Confirmation |
| GSTIN | Structured entry or ADAPI | Not available from this dataset | Company Confirmation |
| Website and HR email domain | Structured entry or ADAPI | DNS, RDAP and crt.sh history | Independent confirmation channel |
| Candidate name and email | Structured entry or ADAPI | Candidate profile and email ownership | Issuance record or Company Confirmation |
| Job title and department | Structured entry or ADAPI | Internal consistency rules | Issuance record or Company Confirmation |
| CTC, fixed, variable, bonus | Structured entry or ADAPI | Decimal arithmetic and conflict flags | Issuance record or Company Confirmation |
| Offer ID | Structured entry or ADAPI | Duplicate and issuance lookup | Issuance record for Enrolled Companies |
| Issue, expiry and joining dates | Structured entry or ADAPI | Date consistency rules | Issuance record or Company Confirmation |
| HR name and designation | Structured entry or ADAPI | HR directory for Enrolled Companies | Company Confirmation for Non-Enrolled Companies |
| Document hash and duplicates | Uploaded file | SHA-256 and normalized text | Review flag only |
| PDF metadata and signature | Uploaded file | Backend PDF inspection | Review flag; never proof of authority |
| QR or verification link | Uploaded file or text | Resolve to OfferTrust issuance token | Issuance record |

Missing fields remain null. `beam-free` maps text and explains anomalies; `gpt-5-nano` is used only on a 403/429 access failure. Neither model can invent Evidence or decide verification, and the used model is recorded.

## Company snapshot evidence

The GOVAPI resource is a dataset snapshot, not live MCA21 access. The API returns fields including CIN, CompanyName, category, class, registration date, registered address, status, state and industrial classification. Exact case-sensitive filters and pagination are required.

The Passport records the source, retrieval time and snapshot caveat. A match supports Company Identity; it cannot establish Offer issuance.

## Domain evidence

`crt.sh`, DNS and RDAP are supporting signals. No certificates, no response and an unavailable lookup are recorded without a fraud verdict.

## Decision rules

1. Authenticated issuance record matches required fields → `VERIFIED`.
2. Authenticated Company Confirmation confirms required fields → `VERIFIED`.
3. Only some required fields are confirmed → `PARTIALLY_VERIFIED`.
4. Confirmation is outstanding → `PENDING_VERIFICATION`.
5. Reliable authenticated denial → reviewer investigation; `REJECTED` only after the reviewer records the decision.
6. Evidence cannot establish authenticity after timeout → `UNVERIFIABLE`.
7. Non-response, public data, certificates, hashes and anomaly scores never produce `VERIFIED` or `REJECTED` alone.

## Status model

- Authenticity Status: `VERIFIED`, `PARTIALLY_VERIFIED`, `PENDING_VERIFICATION`, `UNVERIFIABLE`, `REJECTED`.
- Lifecycle Status: `OFFERED`, `ACCEPTED`, `DECLINED`, `WITHDRAWN`, `JOINED`, `EXPIRED`.
- Processing Status: `QUEUED`, `PROCESSING`, `COMPLETED`, `FAILED`.
- `Suspicious` is a Review Flag, not a status. `EXPIRED` changes Lifecycle only.

## Consent

Three separate permissions: document analysis, company contact and compensation sharing. Compensation is hidden from HR by default. A sharing request names the requesting HR User, fields, purpose and expiry. Revocation stops future disclosure; past access remains in the Audit Log.

## Fraud and registry

A Fraud Report is an allegation. The registry is restricted and evidence-backed: `REPORTED`, `UNDER_REVIEW`, `SUBSTANTIATED`, `NOT_SUBSTANTIATED`, `DISMISSED`, `APPEALED`, `CLOSED`. No automatic blacklisting from similarity or LLM output. Every finding records Evidence, reviewer, reason and appeal history.

## Verification Passport

Shows per-field results, Evidence sources, timestamps, Authenticity Status and Lifecycle Status. It does not expose the original Offer Letter or compensation unless a separate Consent grant applies.
