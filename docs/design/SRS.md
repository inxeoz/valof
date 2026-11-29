# OfferTrust Software Requirements Specification (SRS)

## 1. Document control

| Item | Value |
| --- | --- |
| Document title | OfferTrust Software Requirements Specification |
| Document ID | OT-SRS-001 |
| Version | 1.0 |
| Date | 29 November 2026 |
| Status | Approved baseline for the first build |
| Prepared for | OfferTrust hackathon implementation team |
| Location | `docs/design/SRS.md` |
| Supersedes | No earlier SRS. This document consolidates the approved design pack. |
| Review cycle | Any change to an approved decision requires a new version with a change-log entry. |

### 1.1 Source baseline

| Source | Path | Authority in this SRS |
| --- | --- | --- |
| Problem statement | `Readme.md` | Origin of the features and outcomes traced in section 16. |
| Domain language | `GLOSSARY.md` | Canonical terms; used instead of informal wording. |
| Design specification | `docs/design/spec.md` | Verification, status, consent and fraud rules. |
| Design overview | `docs/design/overview.md` | Product boundary, stack, service ownership, security baseline. |
| Flows | `docs/design/flow.md` | The two demo paths and workflows. |
| Data model | `docs/design/data-model.md` | Entity set and status fields. |
| API and data sketch | `docs/design/api-data.md` | Initial endpoint contract and access rules. |
| UI/UX plan | `docs/design/uiux.md` | Visual system, screens, states, accessibility and anti-slop rules. |
| Test scenarios | `docs/design/test-scenarios.md` | Demo fixtures and acceptance checks. |
| ADR 0001 | `docs/adr/0001-verification-authority.md` | Only issuance records or Company Confirmation can verify an Offer. |
| ADR 0002 | `docs/adr/0002-api-first-stack-with-local-persistence.md` | Stack, providers, LLM fallback and local persistence. |
| ADR 0003 | `docs/adr/0003-canonical-status-model.md` | Three status axes; `Suspicious` is a Review Flag. |
| ADR 0004 | `docs/adr/0004-restricted-fraud-registry.md` | Restricted, evidence-backed registry instead of automatic public blacklisting. |
| UI prototype | `prototype/offertrust-uiux.html` | Clickable, in-memory interaction reference. It makes no API calls and is not a source of production behavior or data. |
| Approved build decisions | Decisions supplied to the documentation task on 29 November 2026 | Highest precedence where they refine or override earlier notes. |

Where sources differ, the order of precedence is: approved build decisions, ADRs, design specification, design overview and flow documents, data and API sketches, UI prototype, problem statement wording. The implementation must not silently resolve a future conflict; it must record the resolution in a change-log entry.

### 1.2 Known source differences resolved here

1. The prototype offers a combined `Reviewer · Admin` login. Production has two seeded roles, `REVIEWER` and `PLATFORM_ADMIN`, with the separate permissions in section 3.
2. The prototype computes verification in browser memory from seeded objects. Production uses the deterministic decision engine in section 7; no client-side code sets Authenticity Status.
3. The prototype simulates the ADAPI quote and shows seeded evidence dates. Production calls the adapters in section 10, records real retrieval times and shows real source metadata.
4. The prototype uses one generic `status` field for requests and grants. Production uses the state machines in section 8 and three separate Offer status axes.
5. The problem statement uses the word `blacklist`. The implemented concept is the restricted Fraud Registry defined in `GLOSSARY.md` and ADR 0004.

### 1.3 Change log

| Version | Date | Change | Approval |
| --- | --- | --- | --- |
| 1.0 | 29 November 2026 | Initial complete SRS derived from the approved design pack and build decisions. | Approved design baseline, 29 November 2026. |

### 1.4 Requirement conventions

- **MUST** and **SHALL** mean a mandatory acceptance condition.
- **MUST NOT** means a prohibited behavior.
- **SHOULD** means a recommended behavior that can be waived only by a documented change to this SRS.
- Requirement IDs are stable. A requirement is never renumbered; a retired requirement is marked `RETIRED` in the change log.
- `FR` means functional requirement, `BR` means business rule, `UC` means use case, `VAL` means validation check, and `A`/`C` mean assumption/constraint.
- All domain terms with an initial capital letter use `GLOSSARY.md`. All money is INR unless another currency is explicitly submitted and recorded.

---

## 2. Purpose and scope

### 2.1 Purpose

This SRS defines the complete first build of OfferTrust: a local web application where Candidates submit recruitment Offers, Enrolled Companies issue authoritative records, supporting Evidence is collected, and a deterministic engine assigns Authenticity Status. It is the contract for implementation, review and acceptance. It specifies behavior, data, interfaces, screens, failure handling and validation without relying on application code, which does not yet exist in the repository.

### 2.2 Product vision

Every Offer can be checked against an authority, every claim in a Verification Passport has a source and a limitation, and every disclosure of compensation or consequential decision is attributable. Candidates control sharing. Companies remain accountable for Offers they issue. Allegations become findings only after human review with recorded Evidence and an appeal path.

### 2.3 In scope for the first build

1. Candidate self-registration, Candidate login and HR login with server-side roles and tenant isolation.
2. Seeded `REVIEWER` and `PLATFORM_ADMIN` accounts.
3. Company profile registration, GOVAPI company-snapshot Evidence and HR membership managed by one Company Admin.
4. Structured Offer entry as the primary submission path, with a review step.
5. Optional ADAPI document ingestion with a displayed credit quote, field extraction and field-level correction.
6. LLM-assisted mapping of extracted text to the Offer schema and anomaly explanation with strict JSON, `beam-free` first and `gpt-5-nano` fallback only on HTTP 403 or 429.
7. GOVAPI snapshot queries, `crt.sh`, DNS and RDAP checks, document hash and metadata checks, and duplicate detection.
8. Deterministic decision engine, three status axes, Review Flags and Verification Passport.
9. Three separate Consent purposes: document analysis, company contact and compensation sharing.
10. Company Confirmation through a limited Verification Request answered by an authenticated HR User.
11. Lifecycle tracking, including expiry from the acceptance deadline.
12. Restricted Fraud Registry with report, review, substantiated or cleared finding, notification and appeal.
13. In-app notifications, Audit Log and read-only Reviewer/Admin workspaces.
14. React + TypeScript + Vite + Tailwind + shadcn/ui frontend, FastAPI + Pydantic + SQLAlchemy + Alembic backend, Supabase Postgres for deployment with SQLite as local fallback, Supabase Storage for deployment with private local storage as fallback, and XState only for upload, verification request, Consent and appeal.

### 2.4 Two demo paths

| Path | Start | Authority | Final Authenticity Status |
| --- | --- | --- | --- |
| A: Enrolled Company | Company Admin registers Company and authorizes HR; HR issues an Offer and creates an issuance record; Candidate submits matching fields. | Authenticated issuance record match. | `VERIFIED`. Lifecycle stays `OFFERED` until an authorized lifecycle event. |
| B: Non-Enrolled Company | Candidate submits an Offer with public and document Evidence; Candidate grants company-contact Consent; a limited Verification Request is sent through an independently identified channel. | Authenticated Company Confirmation. | `PENDING_VERIFICATION` while awaiting response; `VERIFIED` if all required fields are confirmed; `PARTIALLY_VERIFIED` if only some are confirmed; `UNVERIFIABLE` after the configured timeout with no response. Never automatic `REJECTED`. |

### 2.5 Explicitly out of scope

Resume or CV parsing, in-house OCR or PDF-to-text code, blockchain or immutable-ledger records, custom fraud machine-learning models, ATS integrations, broad web scraping, automatic blacklisting, public registry search, business-model or payment logic, email and SMS delivery, third-party managed auth or database services, live MCA21 access, and treatment of a certificate, hash, anomaly explanation or snapshot as proof of issuance. These exclusions are design decisions, not deferred work.

---

## 3. Stakeholders

### 3.1 Actors and responsibilities

| Actor | Responsibility | Data access | Primary screens |
| --- | --- | --- | --- |
| Candidate | Self-registers, submits Offers, reviews Evidence and Passport, grants or revokes Consent, records lifecycle events, reports issues and appeals findings. | Only own Candidate profile, own Offers, own Consents, own notifications and own reports/appeals. | Login/register, dashboard work queue, Submit Offer, Passport, Consent inbox, Reports and appeals, notifications. |
| HR User | Issues Offers for one Company, maintains issuance records, answers Verification Requests, views only fields disclosed by Candidate Consent, updates Company Offer lifecycle. | Only the Company of the active membership and only consented Candidate fields. No global Candidate search. | Login, Company dashboard, Issue Offer, Verification request, Consent, Company offers. |
| Company Admin | An HR role that verifies Company details and manages HR memberships and roles inside one Company. | Own Company profile, memberships and Offers. | Company workspace, members, Issue Offer. |
| Reviewer | Investigates Review Flags, field conflicts, denials and Fraud Reports; records decisions with reasons; handles appeals. | Only assigned cases and their Evidence. No rights to change Offers directly. | Review queue, Case decision, Fraud cases, Audit Log read. |
| Platform Admin | Manages platform access and reads Audit Logs. Seeded. | Platform-wide access control and Audit Log metadata. No routine access to private document bytes. | Admin access, Audit Log. |
| External systems | Provide supporting Evidence or ingestion. GOVAPI, ADAPI, OpenCode inference, `crt.sh`, DNS and RDAP. | No direct access to OfferTrust data. Only the exact payload sent by the server adapter. | None. |

### 3.2 Stakeholder needs addressed

- Students/Candidates need verified offers, clear status and control over compensation sharing (FR-013 to FR-022, FR-052 to FR-064).
- HR professionals need to issue authentic records, check whether a Candidate holds another Offer and see authorized compensation only (FR-023 to FR-032, FR-057 to FR-064).
- Companies need an authentic record of issued Offers and versioned corrections (FR-008, FR-024, FR-025, FR-031).
- Placement coordinators and administrators need queues, auditability and a restricted, reviewable fraud process (FR-071 to FR-090).
- All actors need a restrained workspace that states what is verified, what is not and which source supports each claim (section 11).

### 3.3 Permission boundaries

1. An HR User has exactly one active Company membership for the demo; the backend rejects any request that names another Company.
2. A Reviewer cannot issue Offers, issue Consent grants or edit Candidate profiles.
3. A Platform Admin cannot set Authenticity Status.
4. A Candidate cannot approve Consent for another Candidate's Offer.
5. UI hiding is never the authorization mechanism. Every endpoint performs the check server-side.

---

## 4. Assumptions and constraints

### 4.1 Assumptions

| ID | Assumption |
| --- | --- |
| A-01 | The repository has no application code at the time of writing. Requirements describe a greenfield build. |
| A-02 | The first build is a single-instance local demo on 29 November 2026, India-first, with INR as the default currency. |
| A-03 | Candidate email ownership means control of the registered account. No email-verification service exists in the stack. Profile email is recorded as the account identity used for matching. |
| A-04 | HR identity is established by authenticated session plus active membership in a Company. Company Confirmation is accepted only from that authenticated context. |
| A-05 | An independently identified confirmation channel is resolved from the submitted HR email/website domain, checked against DNS, RDAP and `crt.sh` history, and approved by the receiving HR User's authenticated login. If no channel can be resolved, no Verification Request is sent and status stays `PENDING_VERIFICATION`. |
| A-06 | GOVAPI exposes the data.gov.in company-master snapshot with dataset UUID `4dbe5667-7b6b-41d7-82af-211562424d9a`, accepts the key as query parameter `api-key`, requires exact case-sensitive filters and supports pagination. It returns CIN, CompanyName, category, class, registration date, registered address, status, state and industrial classification. |
| A-07 | The snapshot has a dataset metadata date. That date, not the time of the build, is shown as the snapshot date. GOVAPI is not live MCA21. |
| A-08 | ADAPI is the only document-ingestion provider. It can quote credits before extraction and extract per document. There is no in-house OCR or PDF-to-text pipeline. |
| A-09 | OpenCode inference is reached at `https://opencode.ai/inference/openai/v1`. `beam-free` is the preferred model; `gpt-5-nano` is used only on HTTP 403 or 429 from `beam-free`. A live strict-JSON test of `beam-free` returned `429 FreeUsageLimitError` on 29 November 2026, so fallback is expected in the demo. |
| A-10 | LLM output is mapping and anomaly explanation only. It never creates Evidence about issuance and never sets Authenticity Status. |
| A-11 | `crt.sh`, DNS and RDAP are supporting Evidence. No response, timeout and negative result are all distinct recorded outcomes. |
| A-12 | A genuine digital signature, QR code or verification link is supporting Evidence only. A missing signature is not a fraud finding. |
| A-13 | `Suspicious` is a Review Flag. It never appears as an Authenticity, Lifecycle or Processing Status value. |
| A-14 | Compensation is hidden by default. Disclosure requires an active, field-level, unexpired, unrevoked grant. |
| A-15 | Notifications are in-app only. No email, SMS or push provider is part of the first build. |
| A-16 | The clickable prototype is a static, in-memory file with no API calls. Its data is illustrative and is not loaded as production Evidence. |
| A-17 | Reviewer and Platform Admin accounts are seeded at local startup. Seed credentials come from local configuration, never from source code. |
| A-18 | Demo fixtures can mirror prototype offer IDs so the guided demo is recognizable, but fixture values are never treated as authority. |
| A-19 | Supabase Postgres is the deployment system of record when `DATABASE_URL` is configured. SQLite is the local fallback. Supabase Storage holds deployed documents; local private storage is the fallback. |
| A-20 | The UI language is English. Dates are ISO 8601 in APIs and are rendered readably in the UI. Amounts use Indian digit grouping, for example `INR 12,00,000`. |

### 4.2 Constraints

| ID | Constraint |
| --- | --- |
| C-01 | Stack is fixed: FastAPI, Pydantic, SQLAlchemy, Alembic; Supabase Postgres deployment target with SQLite local fallback; React, TypeScript, Vite, Tailwind, shadcn/ui; XState only for upload, verification request, Consent and appeal. |
| C-02 | Supabase Auth owns passwords and user identity. OfferTrust issues short-lived signed app-cookie sessions with CSRF protection. |
| C-03 | Secrets stay in `.env`. The named keys are `GOVAPI`, `ADAPI`, `OPENCODEAPI`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY` and `SUPABASE_JWKS_URL`. No secret is returned by an API or rendered in the UI. |
| C-04 | External calls run server-side with timeouts, bounded retries and caching. |
| C-05 | Only the decision engine sets Authenticity Status. Hallmarks, hashes, anomalies, public data and non-response never produce `VERIFIED` or `REJECTED` alone. |
| C-06 | No automatic blacklisting. A finding requires an authorized reviewer, Evidence, a reason, notification and an appeal path. |
| C-07 | The registry is not searchable publicly and is not exposed on a Candidate, HR or public endpoint. |
| C-08 | Candidate-facing responses exclude internal reviewer notes and other Candidates' data. HR responses exclude fields without an active Consent grant. |
| C-09 | Accessibility to WCAG 2.1 AA and keyboard completion of core journeys are acceptance criteria, not later enhancements. |
| C-10 | No gradients, emoji, fake charts, decorative cards, sparkle icons, AI badges or marketing copy in operational screens. |
| C-11 | ADAPI credit cost is displayed before extraction. Failed or unavailable ingestion leaves structured entry fully usable. |
| C-12 | Money is stored and compared with exact decimal arithmetic, never binary floating point. |
| C-13 | Audit records are append-only. Past disclosure is not erased when Consent is revoked. |
| C-14 | Supabase Auth is required. Supabase Postgres and Storage are deployment targets. No managed OCR, email, hosting or monitoring service is required. |
| C-15 | All changes to this baseline require a version increment and a change-log entry. |

### 4.3 Glossary pointer

The canonical vocabulary is `GLOSSARY.md` at the repository root. Authors and implementers MUST use those terms in code, API payloads, UI copy and tests. Informal mappings are fixed as follows: `applicant`/`student` → Candidate; `employer`/`organization` → Company; `recruiter` → HR User; `status` → the named status axis; `blacklist` → Fraud Registry; `proof` → Evidence; `resume`/`CV` → out of scope; `verified company` → Enrolled Company when it has an authenticated account, otherwise Non-Enrolled Company.


## 5. Functional requirements

Requirements in this section are mandatory unless marked `SHOULD`. Every requirement has a testable acceptance condition; section 15 names the validation checks.

### 5.1 Identity, authentication and roles

- **FR-001 (MUST) — Candidate self-registration.** `POST /api/v1/auth/register/candidate` accepts full name, email and password, creates a Candidate profile, and returns a session under section 5.1.2 rules. Acceptance: duplicate email registration is rejected with a stable `EMAIL_IN_USE` error; the response never contains the password hash.
- **FR-002 (MUST) — Login.** `POST /api/v1/auth/login` accepts email and password for Candidate, HR, Reviewer and Platform Admin accounts. Acceptance: a valid login sets the session cookie; an invalid login returns the same generic message for unknown email and wrong password.
- **FR-003 (MUST) — Logout.** `POST /api/v1/auth/logout` invalidates the current session and clears the cookie. Acceptance: a subsequent authenticated request returns HTTP 401.
- **FR-004 (MUST) — Session cookie and CSRF token.** Successful login issues a signed JWT in an `HttpOnly` cookie and a separate CSRF token in the JSON body. Acceptance: the cookie cannot be read by JavaScript; every mutating cookie-authenticated request with a missing or invalid CSRF token returns HTTP 403.
- **FR-005 (MUST) — Supabase Auth identity.** Supabase Auth owns password storage, confirmation and user identity. OfferTrust stores only `supabase_auth_user_id` and domain roles. Acceptance: no local password hash or plaintext password is stored, logged or returned.
- **FR-006 (MUST) — Failed-login handling.** Failed logins return one generic error and are counted per account and per source address. Acceptance: after 5 failures in 10 minutes, further attempts from that source receive HTTP 429 until the 10-minute window passes.
- **FR-007 (MUST) — Canonical roles.** The system recognizes `CANDIDATE`, `HR_USER` with Company-scoped roles `COMPANY_ADMIN`, `ISSUER` and `VERIFIER`, `REVIEWER`, and `PLATFORM_ADMIN`. Acceptance: `REVIEWER` and `PLATFORM_ADMIN` accounts exist after seeding; no other role value is accepted.
- **FR-008 (MUST) — Company profile registration.** An authenticated Company Admin can create a Company with legal name, brand name, CIN, registered address and website. Acceptance: the snapshot check in FR-040 runs server-side and records Evidence; the profile stores the source and retrieval time; an HR User cannot create a Company.
- **FR-009 (MUST) — HR membership management.** A Company Admin can invite or approve an HR User, set that user's Company role, and revoke membership. Acceptance: an HR User can hold only one active Company membership; revocation blocks Company endpoints on the next request.
- **FR-010 (MUST) — Server-side authorization.** Every endpoint checks the session role, ownership or Company membership before reading or mutating data. Acceptance: Company A HR receives HTTP 403 for Company B endpoints; Candidate A receives HTTP 403 for Candidate B's Offer; hiding a UI control is never the only check.
- **FR-011 (MUST) — Current user.** `GET /api/v1/auth/me` returns user ID, role, active memberships, Company ID where applicable and display name. Acceptance: the response contains no password hash, secret or internal reviewer note.
- **FR-012 (MUST) — Deactivation.** A Platform Admin can deactivate a user account and a Company Admin can revoke an HR membership. Acceptance: deactivation immediately prevents new sessions and invalidates existing sessions for that user.

### 5.2 Candidate portal

- **FR-013 (MUST) — Candidate work queue.** The Candidate dashboard lists Offers as compact rows showing Authenticity Status, Lifecycle Status, submitted date and the next plain-language action. Acceptance: rows support `All statuses` filtering and search by company or OfferTrust ID; the queue is not a KPI tile dashboard.
- **FR-014 (MUST) — Structured Offer entry.** A Candidate can enter legal company name, CIN, website, HR email, job title, department, currency, CTC, fixed pay, variable pay, joining bonus, other components, issue date, acceptance deadline and joining date. Acceptance: company legal name, job title, currency and issue date are required; missing optional fields remain null and are displayed as `Not available`, never invented.
- **FR-015 (MUST) — Submission review.** Before submit, the Candidate sees every field that will be used for matching, the extraction method and the missing values. Acceptance: submission creates an Offer only from the reviewed draft; editing after review returns to the form.
- **FR-016 (MUST) — Private document upload.** A Candidate who granted document-analysis Consent can upload a PDF or other ADAPI-supported document. Acceptance: the server stores the file outside the web root under a random storage key, records SHA-256, MIME type, size, page count when available and upload time, and serves it only through an authorized download endpoint.
- **FR-017 (MUST) — ADAPI quote.** Before extraction, the server requests and displays the ADAPI credit quote, including page count and credit cost. Acceptance: extraction is not started until the user confirms the quote; if a quote cannot be obtained, the page shows the failure and keeps structured entry available.
- **FR-018 (MUST) — Field-level extraction review.** Extracted fields are shown with value, source text, page reference, confidence and extraction method. Acceptance: the Candidate can correct or delete any extracted value; low-confidence or missing fields remain visible and become null when not accepted.
- **FR-019 (MUST) — Candidate Passport access.** A Candidate can open the Verification Passport for each owned Offer. Acceptance: the Passport shows all three statuses, field-level checks, Evidence sources, retrieval times, limitations and the status history.
- **FR-020 (MUST) — Candidate lifecycle actions.** A Candidate can record `ACCEPTED` or `DECLINED` on an owned Offer and can mark it `JOINED` after acceptance. Acceptance: each action validates the transition in section 8.2, stores an Audit Log event and creates an in-app notification.
- **FR-021 (MUST) — Candidate Consent inbox.** A Candidate can see pending, approved, denied, revoked and expired Consent requests with requester, fields, purpose and expiry, and can approve, partially approve or deny them. Acceptance: an approval with zero selected fields is treated as a denial.
- **FR-022 (MUST) — Candidate report and appeal.** A Candidate can submit a Fraud Report with a description and attached Evidence reference, see the status of own reports, and file an appeal on a substantiated finding. Acceptance: a report starts at `REPORTED`; an appeal starts at `APPEALED` and requires a reason.
- **FR-023 (MUST) — Candidate Offer history.** A Candidate can view previous versions of own submitted Offer fields and the actions attached to them. Acceptance: a revision never overwrites an earlier version; each version shows who changed it and when.

### 5.3 HR and Company portal

- **FR-024 (MUST) — HR work queue.** The HR dashboard starts with incoming Verification Requests, then Company Offers. Acceptance: the queue shows candidate or role, requested fields, expiry and next action; no global Candidate search is present.
- **FR-025 (MUST) — Issue Offer.** An authorized HR User can issue an Offer using the same field set as FR-014. Acceptance: the form mirrors Candidate fields; on submit the server creates an OfferTrust ID and an official issuance record, and the Offer starts `OFFERED` with `PENDING_VERIFICATION` until a Candidate submission matches.
- **FR-026 (MUST) — Issuance preview.** Before creating an issuance record, HR sees a confirmation preview with the exact fields that will become authoritative. Acceptance: submission creates the record only after the preview is confirmed; a change returns to the form.
- **FR-027 (MUST) — OfferTrust ID.** Every issued Offer receives an ID of the form `OT-YYYY-NNNNNN`, unique and immutable. Acceptance: the ID is shown after issuance with the next step: share the verification link or invite the Candidate.
- **FR-028 (MUST) — Verification link sharing.** HR can copy a link that opens the issued Offer to an authenticated Candidate. Acceptance: the link contains the OfferTrust ID only, no token, compensation value or secret; an unauthorized user receives HTTP 403.
- **FR-029 (MUST) — Company Offer list.** HR can list, filter and open only Offers issued by the active Company. Acceptance: the list shows authenticity, lifecycle, processing status and issuance version; cross-Company IDs return HTTP 403.
- **FR-030 (MUST) — Verification request queue.** HR can list open and closed Verification Requests for the active Company. Acceptance: requests show OfferTrust ID, candidate, role, requested fields, expiry and response state as defined in section 8.4.
- **FR-031 (MUST) — Verification response.** HR can confirm all requested fields, partially confirm a subset, deny the Offer, or state inability to verify. Acceptance: a denial or mismatch requires a reason; the request state becomes `CONFIRMED`, `PARTIALLY_CONFIRMED`, `DENIED` or `UNABLE_TO_VERIFY` accordingly and Evidence records the authenticated respondent and time.
- **FR-032 (MUST) — Consent-gated compensation.** HR cannot see Candidate compensation unless an active compensation-sharing grant names that HR User and field. Acceptance: an unapproved field is rendered `Not available` and is omitted from the API response, not merely hidden by CSS.
- **FR-033 (MUST) — Issuance revision.** A Company Admin or issuer can create a new version of an issuance record with a reason. Acceptance: the earlier version remains readable; the decision engine re-checks matched Offers and records a new check rather than silently rewriting history.
- **FR-034 (MUST) — HR lifecycle recording.** HR can record `WITHDRAWN` and `JOINED` for an issued Offer when the transition in section 8.2 is valid. Acceptance: Authenticity Status and its history are unchanged by the lifecycle action.

### 5.4 Evidence and ingestion services

- **FR-035 (MUST) — Structured entry is primary.** Structured entry is available at all times and is the recommended path. Acceptance: with every external provider unavailable, a Candidate can submit an Offer and an Enrolled Company Offer can still reach `VERIFIED` from a matching issuance record.
- **FR-036 (MUST) — ADAPI adapter.** The server uploads the accepted file to ADAPI, requests a preprocessing quote, and starts per-document extraction after confirmation. Acceptance: credential is sent as `Authorization: Bearer <ADAPI>`; no extracted value is stored before the user accepts the field review in FR-018.
- **FR-037 (MUST) — LLM field mapping.** Extracted text is mapped to the Offer schema with `beam-free` through the OpenCode inference endpoint under a strict JSON response contract. Acceptance: malformed JSON, extra fields or schema violations are rejected and recorded as a failed mapping; no field is filled from model guesswork.
- **FR-038 (MUST) — LLM fallback.** `gpt-5-nano` is called only when `beam-free` returns HTTP 403 or 429. Acceptance: no other error or preference triggers fallback; both models use the same strict JSON schema.
- **FR-039 (MUST) — Model provenance.** Every LLM-derived check records the model actually used, schema version, prompt version, raw response reference and retrieval time. Acceptance: the Passport can show that `gpt-5-nano` was used after a `beam-free` 429; no raw secret is included.
- **FR-040 (MUST) — GOVAPI snapshot query.** The server queries data.gov.in dataset UUID `4dbe5667-7b6b-41d7-82af-211562424d9a` with `api-key` as a query parameter, exact case-sensitive filters and pagination until all matching records are retrieved or a configured page cap is reached. Acceptance: filter values are not case-folded by the adapter; filter mismatch is recorded as no match, not as an error or a fraud signal.
- **FR-041 (MUST) — Snapshot Evidence.** A GOVAPI match records legal name, CIN, registration date, status, state, address, category, class, industrial classification, dataset metadata date and retrieval time. Acceptance: the Evidence states that the source is a dated company-master snapshot and cannot prove Offer issuance.
- **FR-042 (MUST) — Domain Evidence.** For a submitted website or HR email domain, the server performs `crt.sh` certificate-history lookup, DNS lookup and RDAP lookup. Acceptance: match, no record, malformed response, timeout and unavailable source are distinct check results; none creates a fraud verdict.
- **FR-043 (MUST) — Document integrity checks.** For an uploaded document the server records SHA-256, MIME type, file size, page count when available and PDF metadata, and checks for a digital signature or QR/verification link. Acceptance: a missing signature, a QR that resolves to no issuance token and metadata anomalies are recorded as supporting Evidence or a Review Flag, never as authority.
- **FR-044 (MUST) — Duplicate detection.** The server checks exact SHA-256 duplicates and normalized-text near duplicates across stored Offer documents. Acceptance: a duplicate produces a Review Flag and links the related Offers; it never automatically changes Authenticity Status or creates a registry finding.
- **FR-045 (MUST) — Evidence preservation.** Every check writes a Verification Check and one or more Evidence records with source type, source reference, observed value, expected value, result from section 7.2, checked time, explanation and preserved raw-response reference where allowed. Acceptance: no status change can occur before its supporting checks and Evidence are committed.

### 5.5 Decision engine

- **FR-046 (MUST) — Sole status authority.** The deterministic decision engine is the only component that writes `authenticity_status`. Acceptance: no API handler, client, reviewer action, LLM result or external adapter writes that field directly.
- **FR-047 (MUST) — Issuance-record verification.** An authenticated issuance record that matches every authority-critical field and every submitted compensation field sets Authenticity Status to `VERIFIED`. Acceptance: the check records which issuance version was matched and the issuer identity.
- **FR-048 (MUST) — Confirmation verification.** An authenticated Company Confirmation that confirms every requested authority-critical and compensation field sets `VERIFIED`. Acceptance: the response reference, respondent, Company and time are recorded.
- **FR-049 (MUST) — Partial verification.** Confirmation of some but not all required fields sets `PARTIALLY_VERIFIED`. Acceptance: the Passport names the unconfirmed fields and the result is not presented as full verification.
- **FR-050 (MUST) — Pending verification.** With an outstanding Verification Request and no authoritative response, status is `PENDING_VERIFICATION`. Acceptance: neither public Evidence nor an anomaly can advance it to `VERIFIED`.
- **FR-051 (MUST) — Denial handling.** An authenticated denial or field mismatch creates a Review Flag and leaves status `PENDING_VERIFICATION` until a Reviewer records a decision. Acceptance: only a Reviewer decision with a recorded reason can set `REJECTED`; no automated path sets it.
- **FR-052 (MUST) — Timeout.** If no authoritative response is received within the configured verification window of 7 calendar days from request creation, status becomes `UNVERIFIABLE`. Acceptance: the Audit Log records the timeout and the Passport states that non-response is not a denial.
- **FR-053 (MUST) — Prohibited authority.** Certificate history, DNS, RDAP, GOVAPI snapshot, SHA-256, PDF metadata, LLM anomaly output and Review Flags cannot alone produce `VERIFIED` or `REJECTED`. Acceptance: a decision-table test covers each source in isolation.
- **FR-054 (MUST) — Decision trace.** Each decision records the rule code applied, input check IDs, previous and new status, time and a short reason. Acceptance: the trace is visible to Reviewer and Platform Admin and is append-only.

### 5.6 Verification Passport

- **FR-055 (MUST) — Field-level report.** The Passport groups results into `What is verified`, `What is not verified` and `Evidence`, with one row per field or check. Acceptance: `Verified` never means all possible fields were checked; each field has its own result.
- **FR-056 (MUST) — Source, time and limitation.** Each Passport row shows the submitted value, check result, source, retrieval or check time and a plain-language limitation. Acceptance: a missing value is `Not available` and a check that was not run is `NOT_CHECKED`.
- **FR-057 (MUST) — Protected content.** The Passport never exposes the original Offer Letter, raw document bytes, internal reviewer notes or compensation values to a viewer without a matching Consent grant. Acceptance: an unauthorized direct download request returns HTTP 403.
- **FR-058 (MUST) — Passport actions.** An authorized Candidate sees `Share selected fields` and `Report issue`; an authorized HR User sees only the share view after a grant. Acceptance: each action opens the corresponding Consent or Fraud Report workflow.
- **FR-059 (MUST) — Current and historical view.** The Passport shows current statuses plus the status history. Acceptance: a lifecycle change to `EXPIRED` or `WITHDRAWN` leaves the authenticity history intact.

### 5.7 Consent

- **FR-060 (MUST) — Separate purposes.** Document analysis, company contact and compensation sharing are separate Consent types with separate records. Acceptance: granting one type never grants another; each grant names field set, purpose and expiry.
- **FR-061 (MUST) — Document-analysis Consent.** Upload and ADAPI ingestion require an active document-analysis Consent. Acceptance: without it, upload is rejected and structured entry remains available.
- **FR-062 (MUST) — Company-contact Consent.** A Verification Request requires an active company-contact Consent naming the purpose and fields. Acceptance: the server rejects request creation without it; the Candidate sees who will be contacted before approval.
- **FR-063 (MUST) — Compensation-sharing request.** An HR User can request named compensation fields for a stated purpose and expiry. Acceptance: the Candidate sees requester name, Company, fields, purpose and expiry; a request with no fields or no purpose is rejected.
- **FR-064 (MUST) — Field-level decision.** The Candidate can approve any subset of requested fields or deny all. Acceptance: only selected fields become visible to the named HR User for the stated window; zero selected fields is a denial.
- **FR-065 (MUST) — Revocation.** The Candidate can revoke a grant at any time. Acceptance: future API responses omit the revoked fields immediately; Audit Log entries of earlier disclosure remain.
- **FR-066 (MUST) — Server-enforced sharing.** Every response containing candidate-controlled fields is filtered by active grants at query time. Acceptance: a direct API call that bypasses the UI still returns only granted fields.
- **FR-067 (MUST) — Disclosure audit.** Each disclosure records grant ID, requester, subject Offer, field names, purpose, time and result. Acceptance: the log is written even when access is denied because a grant is missing, expired or revoked.
- **FR-068 (MUST) — Expiry.** A grant expires at its recorded end time. Acceptance: expired grants no longer disclose fields and appear as `EXPIRED` in the Candidate inbox.

### 5.8 Lifecycle

- **FR-069 (MUST) — Independent axes.** Authenticity Status, Lifecycle Status and Processing Status are separate stored fields and are displayed separately. Acceptance: an Offer can be `VERIFIED` and `EXPIRED` at the same time.
- **FR-070 (MUST) — Lifecycle values.** Lifecycle Status is one of `OFFERED`, `ACCEPTED`, `DECLINED`, `WITHDRAWN`, `JOINED` and `EXPIRED`. Acceptance: no other value is accepted; `Suspicious` is never stored here.
- **FR-071 (MUST) — Candidate lifecycle events.** A Candidate can move an owned Offer from `OFFERED` to `ACCEPTED` or `DECLINED`, and from `ACCEPTED` to `JOINED`. Acceptance: invalid transitions are rejected with `INVALID_LIFECYCLE_TRANSITION`.
- **FR-072 (MUST) — HR lifecycle events.** An issuer can move an issued Offer from `OFFERED` or `ACCEPTED` to `WITHDRAWN`, and can record `JOINED` from `ACCEPTED`. Acceptance: withdrawal requires a reason and does not change authenticity.
- **FR-073 (MUST) — Expiry.** An Offer that remains `OFFERED` or `ACCEPTED` after its acceptance deadline moves to `EXPIRED`. Acceptance: Authenticity Status is unchanged; the event is audited and notified.
- **FR-074 (MUST) — Lifecycle history.** Every lifecycle change records previous state, new state, actor, time and reason. Acceptance: a withdrawn or expired Offer still shows its verification history.
- **FR-075 (MUST) — Lifecycle notification.** A lifecycle change creates in-app notifications for the Candidate and the issuing Company HR Users. Acceptance: notification text states the new lifecycle value and OfferTrust ID without exposing compensation.

### 5.9 Fraud reporting and registry

- **FR-076 (MUST) — Fraud Report.** Any authenticated Candidate, HR User or Reviewer can report a fake or misleading Offer with a description and Evidence references. Acceptance: the report starts at `REPORTED`, records reporter and time, and does not change any Offer status.
- **FR-077 (MUST) — Case creation and assignment.** A Reviewer moves a report to `UNDER_REVIEW` and assigns an owner. Acceptance: the case shows the original Offer, submitted values, Evidence and prior checks side by side.
- **FR-078 (MUST) — Reasoned review.** A Reviewer can close a case as `NOT_SUBSTANTIATED` or `DISMISSED`, or substantiate a finding. Acceptance: each outcome requires a written reason and the Evidence used; an empty reason is rejected.
- **FR-079 (MUST) — Restricted registry finding.** A substantiated finding is written only to the restricted Fraud Registry with subject type, subject ID, finding, Evidence references, reviewer, time and reason. Acceptance: no Candidate, HR or public endpoint can list or search the registry.
- **FR-080 (MUST) — Notification of affected party.** A substantiated finding creates an in-app notification for the affected Candidate, HR User or Company. Acceptance: the notification states the finding, reason reference and appeal action without exposing another party's private data.
- **FR-081 (MUST) — Appeal.** An affected party can file one appeal per substantiated finding within 30 calendar days, with a reason and supporting Evidence. Acceptance: the case becomes `APPEALED`, a Reviewer reassesses it, and closure records whether the finding was upheld or overturned and why.
- **FR-082 (MUST) — No automatic finding.** Similarity, duplicate detection, LLM anomaly output, GOVAPI mismatch, certificate absence and non-response cannot create a substantiated finding. Acceptance: an integration test injects each signal and confirms no registry write.
- **FR-083 (MUST) — Review Flag path.** A Review Flag can open or contribute to a case but never equals a finding. Acceptance: clearing a Review Flag does not require changing authenticity unless the decision engine rule changes.
- **FR-084 (MUST) — Registry access control.** Only assigned Reviewers and Platform Admins can read registry records; access is audited. Acceptance: an HR User or Candidate who guesses a registry case ID receives HTTP 403.
- **FR-085 (MUST) — Reporter visibility.** A reporter can see the state of own report and the final outcome category. Acceptance: internal reviewer notes and another party's Evidence are not included.

### 5.10 Reviewer and Admin workspaces

- **FR-086 (MUST) — Review queue.** Reviewers see cases from Review Flags, mismatches, denials and Fraud Reports with reason, affected Offer and current status. Acceptance: the queue is ordered by creation time and supports filtering by case type and state.
- **FR-087 (MUST) — Case decision.** A Reviewer can record `CLEARED` or `REJECTED` for an Offer review with a mandatory reason. Acceptance: `REJECTED` sets Authenticity Status only through FR-046, writes a decision trace and removes the open Review Flag.
- **FR-088 (MUST) — Side-by-side evidence.** The case screen shows original Offer fields, submitted values, issuance or confirmation evidence, supporting Evidence and previous decisions together. Acceptance: no reviewer screen presents a fraud score as the primary decision surface.
- **FR-089 (MUST) — Audit inspection.** A Platform Admin can query Audit Log entries by actor, action, subject, date range and correlation ID. Acceptance: results are read-only and contain no secrets or raw document bytes.
- **FR-090 (MUST) — Access management.** A Platform Admin can activate or deactivate accounts and can review role assignments reported by Company Admins. Acceptance: every change is audited and a deactivated account cannot authenticate.
- **FR-091 (MUST) — Seeded privileged accounts.** `REVIEWER` and `PLATFORM_ADMIN` accounts are created by the local seed step using configuration-supplied credentials. Acceptance: no privileged credential is committed to source control.
- **FR-092 (MUST) — Internal notes isolation.** Reviewer notes are stored separately from Candidate and HR views. Acceptance: no Candidate, HR or unassigned Reviewer response includes those notes.

### 5.11 Audit Log

- **FR-093 (MUST) — Append-only log.** Consequential actions are written to an append-only Audit Log with actor, action, subject, timestamp, reason and correlation ID. Acceptance: no endpoint updates or deletes an audit event.
- **FR-094 (MUST) — Event catalogue.** Logged events include registration, login, logout, failed login, Company creation, membership change, Offer submission, issuance, issuance revision, document upload, Consent decision, Consent revocation, Verification Request creation and response, status change, Review Flag change, reviewer decision, Fraud Report, registry finding, appeal, notification generation and disclosure decision. Acceptance: each listed event appears in the log with the required fields.
- **FR-095 (MUST) — Actor attribution.** System services write events under their service identity, for example `decision-engine` and `evidence-service`, with the triggering correlation ID. Acceptance: a status change can be traced to the checks that preceded it.
- **FR-096 (MUST) — Disclosure detail.** A disclosure event records grant ID, requester, OfferTrust ID, field names, purpose and allow/deny result. Acceptance: past disclosure remains after revocation.
- **FR-097 (MUST) — Query and export.** Authorized Admin and Reviewer views support filters and read-only export of the visible audit rows. Acceptance: export obeys the same access rules as the screen.
- **FR-098 (MUST) — Redaction.** Passwords, JWTs, CSRF tokens, API keys and raw document bytes are never written to the Audit Log or application logs. Acceptance: a log scan after the full demo finds none of those values.

### 5.12 In-app notifications

- **FR-099 (MUST) — Notification inbox.** Each authenticated actor has an in-app notification inbox with unread and read items. Acceptance: no email or SMS is sent; the inbox is reachable from the workspace header.
- **FR-100 (MUST) — Notification triggers.** Notifications are generated for Offer submission, new Evidence that changes status, verification outcome, Verification Request received and answered, Consent request received, approved, denied or revoked, lifecycle change, Fraud Report state change, registry finding, appeal state change and review decision. Acceptance: each trigger creates exactly one notification per intended recipient per event.
- **FR-101 (MUST) — Actionable items.** A notification shows a short title, timestamp, read state and a link to the relevant workspace screen. Acceptance: clicking the link opens the subject Offer, request, Consent or case when the actor is authorized.
- **FR-102 (MUST) — Safe content.** Notification text contains no compensation value, password, token, private document content or internal reviewer note. Acceptance: a denied-access notification says only that a request requires attention.
- **FR-103 (MUST) — Queue alignment.** Items that need a decision also appear in the relevant Candidate, HR or Reviewer work queue. Acceptance: a pending Consent request appears in both the notification inbox and the Candidate Consent queue.
- **FR-104 (MUST) — Read state.** A user can mark a notification read or unread. Acceptance: read state is persisted per user and does not alter the underlying event or Audit Log.

### 5.13 Configuration and seed behavior

- **FR-105 (MUST) — Configuration.** API keys, session secret, seed credentials, verification window, external timeouts, cache durations, file limits and rate limits are read from environment or local configuration. Acceptance: a scan of source and API responses finds no live secret; changing the verification window changes timeout behavior without code edits.
- **FR-106 (MUST) — Demo seed.** The seed step creates roles, privileged accounts, one Enrolled Company with an authorized HR User and the illustrative Offers, requests and Consents needed for the two guided paths. Acceptance: seeded objects are clearly marked as demo data and are not used as Evidence of real issuance.


## 6. User stories and use cases

### 6.1 User stories

| ID | Story | Acceptance linked to |
| --- | --- | --- |
| US-01 | As a Candidate, I can register and sign in so that I own and control my Offers. | FR-001, FR-002, FR-004, FR-005 |
| US-02 | As a Candidate, I can enter Offer details directly so that I do not depend on document ingestion. | FR-014, FR-015, FR-035 |
| US-03 | As a Candidate, I can upload an Offer Letter and review extracted fields so that I can submit a document without trusting hidden extraction. | FR-016, FR-017, FR-018, FR-036 |
| US-04 | As a Candidate, I can open a Verification Passport and understand what is verified, what is not and why. | FR-019, FR-055, FR-056 |
| US-05 | As a Candidate, I can approve only selected fields for a named HR User so that my compensation is not exposed by default. | FR-060, FR-063, FR-064, FR-066 |
| US-06 | As a Candidate, I can revoke sharing so that future access stops while past disclosures stay auditable. | FR-065, FR-067 |
| US-07 | As a Candidate, I can accept, decline or join an Offer so that the commercial state stays current. | FR-020, FR-071, FR-075 |
| US-08 | As a Candidate, I can report a misleading Offer and appeal a finding so that I have a route to accountability. | FR-022, FR-076, FR-081 |
| US-09 | As an HR User, I can issue an Offer with an OfferTrust ID so that the Company maintains an authentic issuance record. | FR-025, FR-026, FR-027 |
| US-10 | As an HR User, I can answer a Verification Request field by field so that I can confirm or deny without over-sharing. | FR-030, FR-031, FR-032 |
| US-11 | As an HR User, I can see whether a Candidate holds another Offer and view only consented compensation so that I make informed decisions within privacy limits. | FR-024, FR-029, FR-032, FR-066 |
| US-12 | As a Company Admin, I can authorize HR Users for my Company so that only my Company's staff act for it. | FR-008, FR-009, FR-010 |
| US-13 | As a Reviewer, I can inspect conflicts and Evidence side by side and record a reasoned decision so that status changes remain accountable. | FR-086, FR-087, FR-088 |
| US-14 | As a Reviewer, I can investigate a Fraud Report and manage an appeal so that no allegation becomes a finding without review. | FR-077, FR-078, FR-079, FR-081 |
| US-15 | As a Platform Admin, I can inspect the Audit Log and manage access so that actions are traceable. | FR-089, FR-090 |

### 6.2 Use cases

#### UC-01 — Candidate registration and first login
- **Actor:** Candidate. **Preconditions:** no session. **Trigger:** opens registration page.
- **Main flow:** enter name, email and password → FastAPI calls Supabase Auth → `users` and `candidate_profiles` records are linked to the Supabase user → app session cookie and CSRF token issued → Candidate dashboard opens.
- **Alternate:** duplicate email → `EMAIL_IN_USE`; invalid password → validation error; 5 failed logins in 10 minutes → HTTP 429.
- **Postconditions:** one Candidate profile, one Audit Log entry, no password in storage or response. **Requirements:** FR-001 to FR-006, FR-093.

#### UC-02 — Enrolled Company issuance and verification
- **Actors:** Company Admin, HR Issuer, Candidate. **Preconditions:** Company profile exists with snapshot Evidence; HR membership active.
- **Main flow:** HR enters Offer fields → preview → create issuance record and OfferTrust ID → Candidate signs in and enters the same fields → review submission → server collects snapshot, domain and document checks → decision engine matches authority-critical and compensation fields → `VERIFIED` → Passport shows issuance Evidence → Candidate approves a field-level sharing request → HR sees granted fields → disclosure is audited.
- **Alternate:** field mismatch → `PENDING_VERIFICATION` plus Review Flag; compensation withheld → `PARTIALLY_VERIFIED`; GOVAPI unavailable → `NOT_AVAILABLE` Evidence, but a matching issuance record still verifies.
- **Postconditions:** one immutable issuance version, one Verified Offer, Evidence records, Audit Log entries, notifications. **Requirements:** FR-008, FR-009, FR-014, FR-015, FR-025 to FR-027, FR-040, FR-041, FR-047, FR-055, FR-063, FR-067.

#### UC-03 — Non-Enrolled Company confirmation
- **Actor:** Candidate, HR User of the responding Company, Reviewer. **Preconditions:** Candidate has an Offer from a Company without an authenticated issuance record.
- **Main flow:** Candidate grants document-analysis Consent if a file is used → submits structured or ingested fields → GOVAPI, DNS, RDAP, `crt.sh` and document checks write Evidence → Candidate grants company-contact Consent → server resolves an independent channel and creates a limited Verification Request → HR at the responding Company answers from an authenticated session → decision engine applies FR-048, FR-049, FR-051 or FR-052 → Passport updates.
- **Alternate:** no channel → request not sent, status `PENDING_VERIFICATION`; no response for 7 days → `UNVERIFIABLE`; denial → Review Flag and Reviewer decision before `REJECTED`.
- **Postconditions:** evidence-backed status; no public data alone ever verifies. **Requirements:** FR-035 to FR-054, FR-060 to FR-062.

#### UC-04 — Document ingestion with quote and fallback
- **Actor:** Candidate. **Preconditions:** document-analysis Consent active; file is an allowed type and within limits.
- **Main flow:** upload → private storage key and SHA-256 recorded → ADAPI quote shown → user confirms → ADAPI extraction → `beam-free` strict-JSON mapping, with `gpt-5-nano` only on 403/429 → field-level review → Candidate accepts or corrects values → submission review.
- **Alternate:** quote or extraction failure → failure shown, no extracted values stored, structured entry remains; both models fail → mapping marked `NOT_AVAILABLE`, no invented fields.
- **Postconditions:** ingestion provenance and model name recorded; no in-house OCR runs. **Requirements:** FR-016 to FR-018, FR-035 to FR-039, FR-043.

#### UC-05 — Consent-based compensation disclosure
- **Actors:** HR User, Candidate. **Preconditions:** HR has an Offer context and valid Company membership.
- **Main flow:** HR requests named fields with purpose and expiry → Candidate sees requester and fields → Candidate approves a subset → grant becomes active → HR reads only granted fields → disclosure audited.
- **Alternate:** Candidate denies, selects zero fields, revokes, or grant expires → no fields disclosed; denial is audited.
- **Postconditions:** field-level grant or denial, Audit Log entries, notification. **Requirements:** FR-060, FR-063 to FR-068, FR-093 to FR-096.

#### UC-06 — Lifecycle change and expiry
- **Actors:** Candidate, HR User, system scheduler. **Preconditions:** Offer exists with a deadline.
- **Main flow:** authorized actor records an allowed transition → server validates section 8.2 → Audit Log and notifications written → Passport shows new Lifecycle Status with unchanged authenticity.
- **Alternate:** invalid transition → rejected with error code; deadline passes while open → system sets `EXPIRED`.
- **Postconditions:** lifecycle history entry, no authenticity rewrite. **Requirements:** FR-069 to FR-075.

#### UC-07 — Fraud report, finding and appeal
- **Actors:** Reporter, Reviewer, affected party. **Preconditions:** an Offer or party exists to report.
- **Main flow:** report with Evidence → `REPORTED` → Reviewer assigns and investigates → `UNDER_REVIEW` → substantiated or cleared with reason → affected party notified → appeal within 30 days → reassessment → `CLOSED` with outcome.
- **Alternate:** insufficient Evidence → `NOT_SUBSTANTIATED`; malicious or duplicate report → `DISMISSED`; no automatic registry write from similarity or LLM anomaly.
- **Postconditions:** restricted registry record only for substantiated findings, complete appeal history. **Requirements:** FR-076 to FR-085, FR-093.

#### UC-08 — Reviewer rejection of a conflicting Offer
- **Actor:** Reviewer. **Preconditions:** issuance record matched but Candidate identity differs, or authenticated denial received.
- **Main flow:** Reviewer opens case with both values and Evidence → records reason → chooses `REJECTED` → engine writes status and trace → Review Flag cleared → notifications.
- **Alternate:** reason empty → rejected by validation; evidence insufficient → clear the flag and keep `PENDING_VERIFICATION` or `UNVERIFIABLE` per rule.
- **Postconditions:** reasoned, audited decision. **Requirements:** FR-046, FR-051, FR-086 to FR-088.

#### UC-09 — Admin audit inspection
- **Actor:** Platform Admin. **Preconditions:** authenticated admin session.
- **Main flow:** open Audit Log → filter by actor, action, subject, date or correlation ID → read only export.
- **Alternate:** request for privileged record without role → HTTP 403; attempt to alter a log row → no endpoint exists.
- **Postconditions:** no mutation; no secrets in output. **Requirements:** FR-089, FR-090, FR-093 to FR-098.

#### UC-10 — External failure handling
- **Actor:** any authenticated user, system services. **Preconditions:** one or more providers unavailable.
- **Main flow:** adapter times out → bounded retries → check result `NOT_AVAILABLE` with source and time → user sees `Not available` → decision engine applies the rule that treats unavailable supporting Evidence as non-authoritative.
- **Alternate:** ADAPI unavailable → structured entry; `beam-free` 403/429 → `gpt-5-nano`; both LLM calls fail → no mapping; GOVAPI down during issuance match → matching issuance can still verify.
- **Postconditions:** no fraud verdict, no invented values, no status flip caused by failure alone. **Requirements:** FR-035 to FR-054, section 14.


## 7. Business rules and decision matrices

### 7.1 Rule codes and authority

| Rule code | Authority rule | Result |
| --- | --- | --- |
| R1 | Authenticated issuance record matches all authority-critical and submitted compensation fields. | `VERIFIED` |
| R2 | Authenticated Company Confirmation confirms all requested authority-critical and compensation fields. | `VERIFIED` |
| R3 | Authority exists but only some required fields are confirmed. | `PARTIALLY_VERIFIED` |
| R4 | Verification Request is outstanding and no authoritative response exists. | `PENDING_VERIFICATION` |
| R5 | Authenticated denial or mismatch awaits review; reviewer records a reliable denial finding. | `PENDING_VERIFICATION` with Review Flag, then `REJECTED` only after reviewer decision |
| R6 | No authoritative response within 7 calendar days of request creation. | `UNVERIFIABLE` |
| R7 | Only supporting Evidence exists, or a supporting service failed. | Keep current status; never `VERIFIED` or `REJECTED` |
| R8 | Reviewer clears a conflict without a reliable denial finding. | Remove Review Flag; keep or downgrade status using R3, R4 or R6 |

Authority order is: authenticated issuance record, then authenticated Company Confirmation, then human reviewer finding for denial. Public snapshot data, document analysis, domain checks, hashes and model output are never authorities for authenticity.

### 7.2 Check result vocabulary

| Result | Meaning | Allowed use |
| --- | --- | --- |
| `NOT_CHECKED` | The check was not run for this Offer. | Shown as `Not checked`; never counted as a pass. |
| `PASSED` | Expected and observed values agree under the matching rule. | Supports authority only when the source is authoritative. |
| `FAILED` | Expected and observed values disagree under the matching rule. | Produces a Review Flag; never an automatic `REJECTED`. |
| `PARTIALLY_MATCHED` | Some components agree and some do not. | Supports `PARTIALLY_VERIFIED` or a Review Flag. |
| `PENDING_EXTERNAL_CONFIRMATION` | Evidence was collected but an authoritative response is outstanding. | Supports `PENDING_VERIFICATION`. |
| `NOT_AVAILABLE` | Source was absent, failed, timed out or returned no usable record. | Shown with source and time; no fraud verdict. |
| `NOT_APPLICABLE` | The check does not apply to this Offer, for example no file was uploaded. | Shown with the reason it does not apply. |

### 7.3 Field and check matrix

| Field or check | Input | Independent Evidence | Authority for verification | Check code |
| --- | --- | --- | --- | --- |
| Legal company name, CIN | Structured entry or ADAPI | GOVAPI snapshot match | Company profile or Company Confirmation | `COMPANY_IDENTITY_SNAPSHOT` |
| GSTIN | Structured entry or ADAPI | Not available from the company-master dataset | Company Confirmation | `GSTIN_CONFIRMATION` |
| Website and HR email domain | Structured entry or ADAPI | DNS, RDAP and `crt.sh` history | Independent confirmation channel | `DOMAIN_CORROBORATION` |
| Candidate name and email | Structured entry or ADAPI | Candidate profile and account email ownership | Issuance record or Company Confirmation | `CANDIDATE_IDENTITY` |
| Job title and department | Structured entry or ADAPI | Internal consistency rules | Issuance record or Company Confirmation | `ROLE_CONSISTENCY` |
| CTC, fixed, variable, bonus, other components | Structured entry or ADAPI | Decimal arithmetic and conflict flags | Issuance record or Company Confirmation | `COMPENSATION_ARITHMETIC` |
| Offer ID | Structured entry or ADAPI | Duplicate and issuance lookup | Issuance record for Enrolled Companies | `OFFER_ID_LOOKUP` |
| Issue, acceptance-deadline and joining dates | Structured entry or ADAPI | Date consistency rules | Issuance record or Company Confirmation | `DATE_CONSISTENCY` |
| HR name and designation | Structured entry or ADAPI | HR directory for Enrolled Companies | Company Confirmation for Non-Enrolled Companies | `HR_IDENTITY` |
| Document hash and duplicates | Uploaded file | SHA-256 and normalized text | Review Flag only | `DOCUMENT_INTEGRITY` |
| PDF metadata and signature | Uploaded file | Backend PDF inspection | Review Flag; never proof of authority | `PDF_METADATA` |
| QR or verification link | Uploaded file or submitted text | Resolve to OfferTrust issuance token | Issuance record | `QR_LINK` |
| Text-to-schema mapping and anomaly explanation | Extracted text | `beam-free`, or `gpt-5-nano` on 403/429 | None; recorded as model Evidence only | `LLM_MAPPING` |

### 7.4 Matching rules

- **BR-001.** Authority-critical fields are Candidate full name, Candidate account email, Company legal name, job title, issue date and OfferTrust ID when an issuance record exists.
- **BR-002.** Compensation fields are currency, CTC, fixed pay, variable pay, joining bonus and other components. Currency and CTC are required for a compensation match.
- **BR-003.** Full verification requires `PASSED` on every authority-critical field and every submitted compensation field against the same authoritative source.
- **BR-004.** If authority-critical fields pass but a submitted compensation field fails, the result is `PARTIALLY_VERIFIED` with a Review Flag.
- **BR-005.** If any authority-critical field fails, including Candidate identity, the result is `PENDING_VERIFICATION` with a Review Flag. The engine never auto-rejects.
- **BR-006.** Company legal name matching uses Unicode case folding, whitespace collapse and removal of punctuation for comparison; the original value is preserved exactly. CIN matching is exact and case-sensitive.
- **BR-007.** Email matching is exact on the local part and case-insensitive on the domain. An HR email domain must match the submitted or corroborated Company domain.
- **BR-008.** Job title matching uses case folding and whitespace collapse. Department is optional and does not block verification.
- **BR-009.** Date matching uses ISO 8601 dates. An issue date after its acceptance deadline, or a joining date before the issue date, produces `FAILED` on `DATE_CONSISTENCY` and a Review Flag.
- **BR-010.** A submitted `ctc` must equal the sum of all supplied components. Amounts are compared as exact decimals; a difference greater than `0.01` produces `FAILED` on `COMPENSATION_ARITHMETIC`.
- **BR-011.** If one side supplies a compensation component and the other omits it, the field is `PARTIALLY_MATCHED` and the Offer cannot be fully verified from that source.
- **BR-012.** All amounts are non-negative. A negative amount is a validation error at submission and is never stored.
- **BR-013.** Currency defaults to `INR`. A different currency is allowed in structured entry, is recorded verbatim and prevents compensation comparison with an INR issuance record.
- **BR-014.** A GOVAPI filter value is sent exactly as submitted. A case mismatch is `NOT_AVAILABLE` or no match, never an automatic normalization by the adapter.
- **BR-015.** GOVAPI pagination continues until all matching records are read or a configured page cap of 20 pages is reached. Reaching the cap records a partial-result limitation.
- **BR-016.** A GOVAPI match supports Company Identity only. It cannot verify an Offer, a Candidate, a role or compensation.
| **BR-017.** A `crt.sh` record, DNS record or RDAP record supports domain corroboration only. Absence of a record is `NOT_AVAILABLE` or `FAILED` as defined by the check, never a fraud finding.
- **BR-018.** A SHA-256 match between two documents is exact evidence of identical bytes. It is a Review Flag and never proof of which Offer is genuine.
- **BR-019.** Normalized-text near duplicates produce a Review Flag with the compared document IDs and similarity method; no automatic status or registry write.
- **BR-020.** A digital signature, QR code or verification link can support an issuance lookup. A missing signature is `NOT_APPLICABLE` or `NOT_AVAILABLE`, not `FAILED` by itself.
- **BR-021.** An LLM anomaly explanation must cite the source text span it uses. An explanation without a cited span is discarded and recorded as a failed mapping.
- **BR-022.** `gpt-5-nano` is invoked only after `beam-free` returns 403 or 429. Any other `beam-free` failure stops mapping; it does not trigger fallback.
- **BR-023.** The model recorded in Evidence is the model that produced the accepted structured mapping. If fallback was used, the 403/429 response reference is preserved with it.
- **BR-024.** Extracted values are not stored as submitted Offer values until the Candidate accepts them in field review.
- **BR-025.** Missing optional fields remain null and render as `Not available`. The system never fills them from other Offers, public data or model inference.

### 7.5 Decision matrix

| # | Evidence combination | Authenticity Status | Review Flag | Rule |
| --- | --- | --- | --- | --- |
| 1 | Issuance record matches all authority-critical and submitted compensation fields. | `VERIFIED` | No | R1 |
| 2 | Issuance record matches but Candidate identity differs. | `PENDING_VERIFICATION` | Yes | R5 |
| 3 | Issuance record matches authority fields but compensation differs. | `PARTIALLY_VERIFIED` | Yes | R3 |
| 4 | Authenticated Company Confirmation confirms all requested fields. | `VERIFIED` | No | R2 |
| 5 | Authenticated Company Confirmation confirms the Offer but withholds compensation fields. | `PARTIALLY_VERIFIED` | No, unless other conflict exists | R3 |
| 6 | Authenticated denial or mismatch received; no reviewer decision yet. | `PENDING_VERIFICATION` | Yes | R5 |
| 7 | Reviewer records a reliable denial finding with reason and Evidence. | `REJECTED` | Cleared | R5 |
| 8 | No response after 7 calendar days. | `UNVERIFIABLE` | No | R6 |
| 9 | HR answers `UNABLE_TO_VERIFY`. | `PENDING_VERIFICATION`, then `UNVERIFIABLE` at timeout | No | R4, R6 |
| 10 | GOVAPI snapshot match, DNS/RDAP/crt.sh records and document hash only. | Unchanged, normally `PENDING_VERIFICATION` | Only if a documented conflict exists | R7 |
| 11 | `crt.sh` timeout or no records. | Unchanged; no fraud verdict | No | R7 |
| 12 | Same OfferTrust ID appears for two Candidates. | Unchanged | Yes | R7, FR-044 |
| 13 | Verified Offer passes its acceptance deadline. | `VERIFIED`; Lifecycle `EXPIRED` | No | FR-073 |
| 14 | Verified Offer is withdrawn. | `VERIFIED`; Lifecycle `WITHDRAWN`; history preserved | No | FR-034, FR-074 |
| 15 | Both LLM providers fail or return invalid JSON. | Unchanged; mapping `NOT_AVAILABLE` | No | R7 |
| 16 | ADAPI unavailable and Candidate uses structured entry. | Determined by authority Evidence only | No | R7 |
| 17 | Reviewer clears conflict without reliable denial. | `PENDING_VERIFICATION` or `UNVERIFIABLE` per R4/R6 | Cleared | R8 |

### 7.6 Consent rules

- **BR-026.** Each Consent record has exactly one purpose: `DOCUMENT_ANALYSIS`, `COMPANY_CONTACT` or `COMPENSATION_SHARING`.
- **BR-027.** A Consent grant names the requester, Company when applicable, OfferTrust ID, field set, purpose, created time and expiry time.
- **BR-028.** Default compensation visibility for HR is deny. No field is disclosed without an active grant that includes the field.
- **BR-029.** A Candidate can approve a strict subset of requested fields. Unselected fields are denied for that request.
- **BR-030.** Revocation takes effect on the next authorization check. It does not delete earlier disclosure events.
- **BR-031.** A grant expires automatically at the recorded expiry time. Expiry is distinct from revocation and denial.
- **BR-032.** Company-contact Consent is required before a Verification Request is created, and the Contact request must state the fields that may be discussed.
- **BR-033.** Document-analysis Consent is required before upload and before any document is sent to ADAPI.
- **BR-034.** A rejected Consent request cannot be reactivated; the HR User must create a new request.

### 7.7 Fraud and registry rules

- **BR-035.** A Fraud Report is an allegation. Submission does not change Authenticity Status, Lifecycle Status, Processing Status or registry membership.
- **BR-036.** Only an assigned Reviewer can substantiate a finding, and only with written Evidence references and a reason.
- **BR-037.** A substantiated finding is limited to the subject, finding category, Evidence, reason, reviewer, time and appeal history. It is not a public score or list.
- **BR-038.** An affected party has 30 calendar days from notification to appeal. A late appeal is rejected with a recorded reason.
- **BR-039.** Reassessment can uphold or overturn a finding. An overturned finding is closed, removed from active registry view and kept in the audit history.
- **BR-040.** Similarity, duplicate detection, LLM anomalies, public-data mismatch and non-response can open a case but cannot decide one.
- **BR-041.** Review Flags and registry findings are separate records. Clearing a flag does not remove a substantiated finding; overturning a finding does not automatically clear unrelated flags.

### 7.8 Processing and timeout rules

- **BR-042.** A submitted Offer starts Processing Status `QUEUED`, becomes `PROCESSING` while checks run, then `COMPLETED` when all planned checks finish or `FAILED` when the pipeline cannot finish. A `FAILED` Processing Status does not change Authenticity Status.
- **BR-043.** External adapter retries are bounded at two attempts after the initial call, with exponential backoff of 1 second and 2 seconds. A source that still fails records `NOT_AVAILABLE`.
- **BR-044.** The verification window is 7 calendar days from Verification Request creation. Configuration can change the value; the value used is recorded on the request.
- **BR-045.** A lifecycle expiry check runs at least once per hour and on application startup for Offers whose deadline passed during downtime.

- **BR-046.** A late authoritative response arriving within 30 calendar days after an `UNVERIFIABLE` timeout is evaluated by R1 to R3. After that window it creates a Review case without changing status automatically.

### 7.9 Deterministic decision procedure

```text
INPUT offer, checks, evidence, request, now
IF authoritative_issuance_exists AND all_authority_critical_match AND all_submitted_compensation_match:
    RETURN VERIFIED, rule=R1
IF authenticated_confirmation_exists AND all_requested_fields_confirmed:
    RETURN VERIFIED, rule=R2
IF authoritative_source_exists AND partial_fields_confirmed:
    RETURN PARTIALLY_VERIFIED, rule=R3
IF request_outstanding AND now < request.created_at + verification_window:
    RETURN PENDING_VERIFICATION, rule=R4
IF authenticated_denial_exists:
    ADD ReviewFlag
    RETURN PENDING_VERIFICATION, rule=R5
IF request_created AND now >= request.created_at + verification_window AND no authoritative_response:
    RETURN UNVERIFIABLE, rule=R6
RETURN current_status, rule=R7
```

The procedure is evaluated in this order for every submitted Offer and after every new authoritative event. A reviewer decision is an additional input that can set `REJECTED` only through rule R5 and only with a recorded reason.


## 8. Status and state transition tables

Statuses are stored separately and shown with text plus color. No screen combines the three axes into one badge.

### 8.1 Authenticity Status transitions

| From | To | Trigger and guard | Actor | Side effects |
| --- | --- | --- | --- | --- |
| none | `PENDING_VERIFICATION` | Offer submitted with no authoritative match; rule R4. | Candidate or HR submission | Checks and Evidence committed before status; Audit Log entry. |
| `PENDING_VERIFICATION` | `VERIFIED` | Issuance match (R1) or authenticated confirmation of all fields (R2). | Decision engine | Decision trace, notification, Passport update. |
| `PENDING_VERIFICATION` | `PARTIALLY_VERIFIED` | Authority exists for some required fields; rule R3. | Decision engine | Decision trace lists unconfirmed fields. |
| `PENDING_VERIFICATION` | `UNVERIFIABLE` | Verification window expired with no authoritative response; rule R6. | Decision engine | Decision trace states non-response is not denial; notification. |
| `PENDING_VERIFICATION` | `REJECTED` | Reviewer records a reliable denial finding with reason and Evidence; rule R5. | Reviewer through decision engine | Decision trace, Review Flag cleared if linked, notification. |
| `PARTIALLY_VERIFIED` | `VERIFIED` | Remaining required fields confirmed by an authoritative source. | Decision engine | Decision trace and notification. |
| `PARTIALLY_VERIFIED` | `REJECTED` | Reviewer records reliable denial with reason. | Reviewer through decision engine | Decision trace, notification. |
| `PARTIALLY_VERIFIED` | `UNVERIFIABLE` | The partial authoritative source is invalidated and no other authority exists at timeout. | Decision engine | Decision trace names the invalidated source. |
| `UNVERIFIABLE` | `VERIFIED` | Authoritative response arrives within 30 calendar days of timeout; R1 or R2. | Decision engine | Decision trace records late response and original timeout. |
| `UNVERIFIABLE` | `PARTIALLY_VERIFIED` | Partial authoritative response arrives within 30 calendar days of timeout; R3. | Decision engine | Decision trace records late response. |
| `REJECTED` | `PENDING_VERIFICATION` | Reviewer reopens the case with new authoritative Evidence and a recorded reason. | Reviewer through decision engine | Reopen is audited; new Verification Request may be created. |
| `VERIFIED` | `PENDING_VERIFICATION` | Authoritative issuance version is revised or invalidated and no other authority remains. | Decision engine after FR-033 | New check records old and new issuance versions. |
| `VERIFIED` | `REJECTED` | Reviewer finds reliable Evidence that the authoritative record was false. | Reviewer through decision engine | Mandatory reason, Evidence references, notification. No Lifecycle change. |

A late authoritative response more than 30 calendar days after timeout does not change Authenticity Status automatically. It creates a Review case with the response attached.

### 8.2 Lifecycle Status transitions

| From | To | Actor | Guard | Side effects |
| --- | --- | --- | --- | --- |
| `OFFERED` | `ACCEPTED` | Candidate | Owns Offer; deadline not passed | Audit event, notification to issuing Company. |
| `OFFERED` | `DECLINED` | Candidate | Owns Offer | Audit event, notification to issuing Company. |
| `OFFERED` | `WITHDRAWN` | HR Issuer or Company Admin | Active membership in issuing Company; reason required | Audit event, notification to Candidate. |
| `OFFERED` | `EXPIRED` | Scheduler | Acceptance deadline passed and no decision recorded | Audit event, notifications. |
| `ACCEPTED` | `JOINED` | Candidate or HR Issuer | Ownership or Company membership; joining date valid | Audit event, notifications. |
| `ACCEPTED` | `WITHDRAWN` | HR Issuer or Company Admin | Reason required | Audit event, notification to Candidate. |
| `ACCEPTED` | `EXPIRED` | Scheduler | Acceptance deadline passed and not joined | Audit event, notifications. |
| `DECLINED`, `WITHDRAWN`, `JOINED`, `EXPIRED` | any | None | Terminal states have no outgoing transition | An attempt returns `INVALID_LIFECYCLE_TRANSITION`. |

Lifecycle transitions never write `authenticity_status` and never change previous lifecycle history.

### 8.3 Processing Status transitions

| From | To | Trigger | Side effects |
| --- | --- | --- | --- |
| none | `QUEUED` | Offer submitted or authoritative event received | Processing record created with correlation ID. |
| `QUEUED` | `PROCESSING` | Worker begins planned checks | Check rows created. |
| `PROCESSING` | `COMPLETED` | All planned checks finished, including unavailable results | Decision engine invoked; status written after Evidence commit. |
| `PROCESSING` | `FAILED` | Pipeline cannot finish, for example database error | Failure reason recorded; Authenticity Status unchanged. |
| `FAILED` | `QUEUED` | Authorized re-run by Reviewer or Platform Admin | New correlation ID; prior failure retained. |
| `QUEUED` | `FAILED` | Worker cannot start the job | Failure reason recorded; structured entry remains available. |

### 8.4 Verification Request states

| From | To | Trigger | Guard |
| --- | --- | --- | --- |
| none | `DRAFT` | HR or system prepares a limited request | Named fields and purpose present. |
| `DRAFT` | `AWAITING_CONSENT` | Candidate shown the requester and fields | Company-contact Consent requested. |
| `AWAITING_CONSENT` | `SENT` | Candidate approves company contact | Active Consent record. |
| `SENT` | `AWAITING_RESPONSE` | Independently identified channel resolved and request delivered to HR queue | Responding HR authenticated in that Company. |
| `AWAITING_CONSENT` | `WITHDRAWN_BY_CANDIDATE` | Candidate denies or revokes company contact | No request delivered. |
| `DRAFT` | `CANCELLED` | Candidate or HR cancels before sending | No response recorded. |
| `AWAITING_RESPONSE` | `CONFIRMED` | HR confirms all requested fields | Authenticated response; reason not required for confirmation. |
| `AWAITING_RESPONSE` | `PARTIALLY_CONFIRMED` | HR confirms a non-empty subset | Authenticated response. |
| `AWAITING_RESPONSE` | `DENIED` | HR denies the Offer | Reason required. |
| `AWAITING_RESPONSE` | `UNABLE_TO_VERIFY` | HR states inability to verify | Reason recorded. |
| `AWAITING_RESPONSE` | `EXPIRED` | 7 calendar days pass with no response | Timeout rule R6. |
| `EXPIRED` | `CONFIRMED` or `PARTIALLY_CONFIRMED` | Late authoritative response within 30 calendar days | Decision trace records late receipt. |

### 8.5 Consent states

| From | To | Trigger | Guard |
| --- | --- | --- | --- |
| none | `AWAITING_CANDIDATE` | HR requests compensation sharing, or system requests document/company-contact Consent | Requester, purpose, fields and expiry present. |
| `AWAITING_CANDIDATE` | `APPROVED` | Candidate approves one or more fields | At least one field selected. |
| `AWAITING_CANDIDATE` | `DENIED` | Candidate denies or approves zero fields | Denial recorded in Audit Log. |
| `APPROVED` | `REVOKED` | Candidate revokes before expiry | Future disclosure blocked; past disclosure retained. |
| `APPROVED` | `EXPIRED` | Expiry time passes | Future disclosure blocked. |

### 8.6 Document ingestion states (XState)

| From | To | Trigger | Guard |
| --- | --- | --- | --- |
| none | `UPLOADING` | Candidate selects an allowed file | Document-analysis Consent active; size and type accepted. |
| `UPLOADING` | `STORED` | Upload completes | SHA-256 and storage key recorded. |
| `UPLOADING` | `FAILED` | Upload or validation fails | Error shown; structured entry remains. |
| `STORED` | `QUOTE_PENDING` | Candidate requests extraction quote | Provider configured. |
| `QUOTE_PENDING` | `QUOTED` | ADAPI returns credits | Quote shown before extraction. |
| `QUOTE_PENDING` | `FAILED` | Quote unavailable | No extraction started. |
| `QUOTED` | `EXTRACTING` | Candidate confirms quote | Credit cost acknowledged. |
| `EXTRACTING` | `EXTRACTED` | Extraction and mapping complete | Strict JSON accepted; model recorded. |
| `EXTRACTING` | `FAILED` | Extraction, mapping or JSON validation fails | No values stored; structured entry remains. |
| `EXTRACTED` | `REVIEWED` | Candidate accepts, corrects or deletes fields | Field-level review complete. |
| `STORED` or `QUOTED` | `SKIPPED` | Candidate chooses structured entry | No extraction charge incurred. |

### 8.7 Fraud case states

| From | To | Trigger | Guard |
| --- | --- | --- | --- |
| none | `REPORTED` | Candidate, HR User or Reviewer submits report | Description present; Evidence reference optional but recorded when supplied. |
| `REPORTED` | `UNDER_REVIEW` | Reviewer accepts case | Assigned Reviewer recorded. |
| `UNDER_REVIEW` | `SUBSTANTIATED` | Reviewer finds sufficient Evidence | Reason and Evidence references required; registry write and notification. |
| `UNDER_REVIEW` | `NOT_SUBSTANTIATED` | Evidence insufficient to substantiate | Reason required. |
| `UNDER_REVIEW` | `DISMISSED` | Report is malicious, duplicate or outside scope | Reason required. |
| `SUBSTANTIATED` | `APPEALED` | Affected party files appeal within 30 days | Reason present. |
| `SUBSTANTIATED` | `CLOSED` | No appeal within 30 days | Closure reason states no appeal filed. |
| `APPEALED` | `CLOSED` | Reviewer completes reassessment | Outcome `UPHELD` or `OVERTURNED` and reason recorded. |
| `NOT_SUBSTANTIATED` or `DISMISSED` | `CLOSED` | Reviewer finalises | Reason recorded. |

### 8.8 Appeal states (XState)

| From | To | Trigger | Guard |
| --- | --- | --- | --- |
| none | `NOT_FILED` | Finding substantiated | 30-day appeal window recorded. |
| `NOT_FILED` | `FILED` | Affected party submits reason and Evidence | Within appeal window. |
| `NOT_FILED` | `CLOSED_NO_APPEAL` | Appeal window passes | Case closure recorded. |
| `FILED` | `UNDER_REASSESSMENT` | Reviewer accepts appeal | Reviewer assigned. |
| `UNDER_REASSESSMENT` | `CLOSED_UPHELD` | Finding upheld | Reason recorded. |
| `UNDER_REASSESSMENT` | `CLOSED_OVERTURNED` | Finding overturned | Reason recorded; active registry view updated. |

### 8.9 Review Flag states

| From | To | Trigger | Guard |
| --- | --- | --- | --- |
| none | `OPEN` | Duplicate, mismatch, denial, anomaly or conflicting public Evidence | Reason code recorded; authenticity unchanged. |
| `OPEN` | `LINKED_CASE` | Reviewer opens or links a Fraud or Offer review case | Case ID recorded. |
| `OPEN` | `CLEARED` | Reviewer clears with reason | No authenticity change unless a decision rule applies. |
| `LINKED_CASE` | `CLEARED` | Case decision clears the flag | Decision reference recorded. |


## 9. Data requirements

### 9.1 Storage and persistence

1. Supabase Postgres is the deployment system of record when `DATABASE_URL` is configured; SQLite is the local fallback. SQLAlchemy models define the schema and Alembic migrations create and evolve it. A baseline migration creates every table in section 9.3.
2. Private documents, preserved external responses and audit exports live in a local object store outside the web root. Access is only through authorized endpoints.
3. Storage keys are random UUID values with no original filename in the path. Original filenames are stored as metadata and are never used to build a URL.
4. Money is stored as integer paise in INR or the minor unit of the recorded currency. `INR 12,00,000` is stored as `120000000`. No binary floating point is used for amounts.
5. Timestamps are stored in UTC as ISO 8601 strings. Dates without a time, such as issue date, use `YYYY-MM-DD`.
6. Every row that can change has `created_at`, `updated_at` and a version field where history is required.
7. Audit events, Evidence records, issuance versions and decision traces are append-only. A correction adds a new row with a reason.

### 9.2 Identifier formats

| Identifier | Format | Scope |
| --- | --- | --- |
| User ID | `USR-<uuid>` | Primary key |
| Company ID | `COM-<uuid>` | Primary key |
| OfferTrust ID | `OT-YYYY-NNNNNN` | Unique public Offer reference |
| Issuance version ID | `IV-<uuid>` | Primary key; unique with `(offer_trust_id, version)` |
| Document ID | `DOC-<uuid>` | Primary key |
| Evidence ID | `EV-<uuid>` | Primary key |
| Verification Check ID | `CHK-<uuid>` | Primary key |
| Verification Request ID | `VR-YYYY-NNN` | Unique public reference |
| Consent ID | `CR-YYYY-NNN` | Unique public reference |
| Fraud Report ID | `FR-YYYY-NNN` | Unique public reference |
| Fraud Case ID | `FC-<uuid>` | Primary key |
| Appeal ID | `AP-<uuid>` | Primary key |
| Review Flag ID | `RF-<uuid>` | Primary key |
| Decision Trace ID | `DT-<uuid>` | Primary key |
| Notification ID | `NT-<uuid>` | Primary key |
| Audit ID | `AUD-<uuid>` | Primary key |

### 9.3 Entity dictionary

#### Identity and Company

| Entity | Attributes | Constraints and notes |
| --- | --- | --- |
| `users` | `id`, `supabase_auth_user_id`, `email`, `display_name`, `role`, `active`, `token_version`, `created_at`, `updated_at` | `supabase_auth_user_id` unique; `email` unique after lowercasing; no password hash is stored; `token_version` invalidates old app sessions on logout or deactivation. |
| `candidate_profiles` | `id`, `user_id`, `full_name`, `account_email`, `phone`, `location`, `created_at` | One profile per Candidate user; `account_email` copies the authenticated account email at registration and is the matching identity; `phone` and `location` nullable. |
| `companies` | `id`, `legal_name`, `brand_name`, `cin`, `registered_address`, `website`, `status`, `state`, `category`, `class`, `registration_date`, `industrial_classification`, `snapshot_date`, `source_reference`, `created_at` | `legal_name` required; `cin` unique when present and stored exactly as returned; snapshot fields carry source and dataset metadata date. |
| `company_memberships` | `id`, `user_id`, `company_id`, `role`, `active`, `approved_by`, `created_at`, `revoked_at` | One active membership per user; role is `COMPANY_ADMIN`, `ISSUER` or `VERIFIER`; revocation keeps the row. |

#### Offers and issuance

| Entity | Attributes | Constraints and notes |
| --- | --- | --- |
| `offers` | `id`, `offer_trust_id`, `candidate_user_id`, `company_id`, `submission_source`, `authenticity_status`, `lifecycle_status`, `processing_status`, `currency`, `ctc_minor`, `fixed_minor`, `variable_minor`, `bonus_minor`, `other_minor`, `job_title`, `department`, `issue_date`, `acceptance_deadline`, `joining_date`, `created_at`, `updated_at` | `offer_trust_id` unique; three status enums; amounts nullable except `ctc_minor`; all amounts non-negative; `submission_source` is `STRUCTURED` or `ADAPI`. |
| `offer_versions` | `id`, `offer_id`, `version`, `field_values`, `reason`, `actor_id`, `created_at` | Version increases monotonically; full prior field snapshot stored as JSON; never updated. |
| `offer_documents` | `id`, `offer_id`, `storage_key`, `original_filename`, `mime_type`, `size_bytes`, `sha256`, `page_count`, `ingestion_state`, `uploaded_by`, `created_at` | `storage_key` random; `sha256` indexed; `ingestion_state` follows section 8.6; MIME allowlist enforced at upload. |
| `offer_extracted_fields` | `id`, `document_id`, `offer_id`, `field_name`, `value`, `source_text`, `page`, `confidence`, `extraction_method`, `model_used`, `accepted`, `created_at` | One row per candidate field; `accepted` false values are retained but not used for matching; `confidence` is informational, never authority. |
| `issuance_records` | `id`, `offer_trust_id`, `company_id`, `version`, `candidate_name`, `candidate_email`, `job_title`, `department`, `currency`, `ctc_minor`, `fixed_minor`, `variable_minor`, `bonus_minor`, `other_minor`, `issue_date`, `acceptance_deadline`, `joining_date`, `issuer_user_id`, `reason`, `active`, `created_at` | Unique `(offer_trust_id, version)`; only one version active; earlier versions retained; created only by authorized HR. |

#### Verification

| Entity | Attributes | Constraints and notes |
| --- | --- | --- |
| `verification_checks` | `id`, `offer_id`, `code`, `result`, `expected_value`, `observed_value`, `explanation`, `evidence_ids`, `rule_code`, `created_at` | `code` from section 7.3; `result` from section 7.2; indexed by `(offer_id, code)`. |
| `verification_evidence` | `id`, `check_id`, `source_type`, `source_reference`, `observed_value`, `retrieved_at`, `snapshot_date`, `raw_reference`, `model_used`, `schema_version`, `limitations`, `created_at` | `source_type` includes `GOVAPI_SNAPSHOT`, `DOMAIN_DNS`, `DOMAIN_RDAP`, `CRT_SH`, `DOCUMENT_LOCAL`, `ADAPI`, `LLM`, `ISSUANCE_RECORD`, `COMPANY_CONFIRMATION`, `CANDIDATE_PROFILE`. Raw responses stay in private storage. |
| `verification_requests` | `id`, `offer_id`, `recipient_company_id`, `recipient_user_id`, `requested_fields`, `purpose`, `consent_id`, `channel_reference`, `state`, `response`, `reason`, `verification_window_days`, `expires_at`, `created_at`, `responded_at` | `state` from section 8.4; `response` is `CONFIRMED`, `PARTIALLY_CONFIRMED`, `DENIED` or `UNABLE_TO_VERIFY` when present; window default from BR-044. |
| `decision_traces` | `id`, `offer_id`, `rule_code`, `input_check_ids`, `previous_status`, `new_status`, `reason`, `actor`, `created_at` | Append-only; written by the decision engine only. |
| `review_flags` | `id`, `offer_id`, `reason_code`, `description`, `state`, `linked_case_id`, `created_by`, `created_at`, `cleared_at` | `state` from section 8.9; flag never stores a fraud verdict. |

#### Consent and sharing

| Entity | Attributes | Constraints and notes |
| --- | --- | --- |
| `consents` | `id`, `offer_id`, `candidate_user_id`, `purpose`, `requester_user_id`, `requester_company_id`, `fields`, `purpose_text`, `state`, `expires_at`, `decided_at`, `revoked_at`, `created_at` | Purpose is one of section 7.6; state from section 8.5; `fields` is a non-empty list for granted requests. |
| `compensation_sharing_grants` | `id`, `consent_id`, `offer_id`, `requester_user_id`, `approved_fields`, `purpose_text`, `expires_at`, `revoked_at`, `created_at` | Created only from an approved `COMPENSATION_SHARING` Consent; disclosure checks this table at request time. |

#### Fraud and review

| Entity | Attributes | Constraints and notes |
| --- | --- | --- |
| `fraud_reports` | `id`, `offer_id`, `reporter_user_id`, `subject_type`, `subject_id`, `description`, `evidence_references`, `state`, `created_at` | `state` from section 8.7; `subject_type` is `OFFER`, `CANDIDATE`, `HR_USER` or `COMPANY`. |
| `fraud_cases` | `id`, `report_id`, `assignee_user_id`, `state`, `findings`, `evidence_references`, `reason`, `decided_at`, `created_at` | Only Reviewers update cases; findings are written here and in the restricted registry record. |
| `fraud_registry_findings` | `id`, `case_id`, `subject_type`, `subject_id`, `finding`, `evidence_references`, `reviewer_user_id`, `reason`, `active`, `created_at` | Restricted table; no public, Candidate or HR endpoint reads it; overturned findings have `active = false` and remain in history. |
| `appeals` | `id`, `case_id`, `finding_id`, `filed_by`, `reason`, `evidence_references`, `state`, `outcome`, `created_at`, `closed_at` | State from section 8.8; one appeal per finding; outcome is `UPHELD` or `OVERTURNED` when closed. |

#### Audit and notification

| Entity | Attributes | Constraints and notes |
| --- | --- | --- |
| `audit_logs` | `id`, `actor`, `actor_user_id`, `action`, `subject_type`, `subject_id`, `reason`, `correlation_id`, `metadata`, `created_at` | Append-only; `metadata` must not contain secrets or raw document bytes; indexed by `(created_at, actor, action)`. |
| `notifications` | `id`, `user_id`, `title`, `body`, `link`, `event_type`, `subject_id`, `read`, `created_at` | Body follows FR-102; one row per recipient per event; `link` is an application route, not a secret-bearing token. |

### 9.4 Enumerations

| Enumeration | Values |
| --- | --- |
| Authenticity Status | `VERIFIED`, `PARTIALLY_VERIFIED`, `PENDING_VERIFICATION`, `UNVERIFIABLE`, `REJECTED` |
| Lifecycle Status | `OFFERED`, `ACCEPTED`, `DECLINED`, `WITHDRAWN`, `JOINED`, `EXPIRED` |
| Processing Status | `QUEUED`, `PROCESSING`, `COMPLETED`, `FAILED` |
| Check Result | `NOT_CHECKED`, `PASSED`, `FAILED`, `PARTIALLY_MATCHED`, `PENDING_EXTERNAL_CONFIRMATION`, `NOT_AVAILABLE`, `NOT_APPLICABLE` |
| Consent Purpose | `DOCUMENT_ANALYSIS`, `COMPANY_CONTACT`, `COMPENSATION_SHARING` |
| Consent State | `AWAITING_CANDIDATE`, `APPROVED`, `DENIED`, `REVOKED`, `EXPIRED` |
| Verification Request State | `DRAFT`, `AWAITING_CONSENT`, `SENT`, `AWAITING_RESPONSE`, `CONFIRMED`, `PARTIALLY_CONFIRMED`, `DENIED`, `UNABLE_TO_VERIFY`, `EXPIRED`, `WITHDRAWN_BY_CANDIDATE`, `CANCELLED` |
| Fraud Case State | `REPORTED`, `UNDER_REVIEW`, `SUBSTANTIATED`, `NOT_SUBSTANTIATED`, `DISMISSED`, `APPEALED`, `CLOSED` |
| Appeal State | `NOT_FILED`, `FILED`, `UNDER_REASSESSMENT`, `CLOSED_UPHELD`, `CLOSED_OVERTURNED`, `CLOSED_NO_APPEAL` |
| Review Flag State | `OPEN`, `LINKED_CASE`, `CLEARED` |
| Ingestion State | `UPLOADING`, `STORED`, `QUOTE_PENDING`, `QUOTED`, `EXTRACTING`, `EXTRACTED`, `REVIEWED`, `FAILED`, `SKIPPED` |

`Suspicious` is not a value in any enumeration. It is represented only by a `review_flags` row.

### 9.5 Data classification

| Class | Examples | Handling |
| --- | --- | --- |
| Public-reference | Company legal name, OfferTrust ID, snapshot metadata | May appear in a Passport or workspace when linked to an authorized Offer. No global public directory exists. |
| Confidential | Candidate name, email, Offer fields, compensation, Consent records | Visible only to the owning Candidate or an authorized HR User with an active grant. |
| Restricted | Password hashes, API keys, session secret, private documents, registry findings, reviewer notes, raw external responses | Never returned to an unauthorized actor; keys in `.env`; documents in private storage; registry only to assigned Reviewers and Platform Admin. |
| Audit | Audit events, decision traces, disclosure events | Append-only, readable by authorized Reviewer and Platform Admin, redacted of secrets. |

### 9.6 Validation and seed data

1. Pydantic models enforce required fields, enums, non-negative amounts, ISO dates and a maximum of 100 items per list response.
2. A document upload is limited to 10 MB and the MIME allowlist configured for ADAPI-supported files. Unsupported files are rejected before storage.
3. The seed step creates the privileged accounts, an Enrolled Company, its HR users, a Candidate account, the two demo paths' Offers, one Verification Request and one Consent request. Seed values mirror the prototype where useful.
4. Seed data is labelled `DEMO` in metadata. No seeded field is read by the decision engine as authoritative unless it was written through the normal issuance or confirmation endpoint.
5. No automatic deletion runs in the first build. Retention for the demo is the lifetime of the local installation; an operator removes the SQLite file and private store together when retiring the demo.


## 10. Interface requirements

### 10.1 API conventions

1. All application endpoints are under `/api/v1`, accept and return JSON encoded as UTF-8, and are defined with Pydantic request and response models.
2. The session cookie is named `offertrust_session`. It is `HttpOnly`, `SameSite=Lax`, `Secure` outside local HTTP development and has a 30-minute expiry. There is no refresh token; the user signs in again after expiry.
3. The CSRF token is returned by login and by `GET /auth/csrf`. Mutating cookie-authenticated requests must send it in the `X-CSRF-Token` header.
4. Errors use the shape `{"error":{"code":"INVALID_LIFECYCLE_TRANSITION","message":"...","correlation_id":"...","details":[]}}`. HTTP codes are `400` bad request, `401` unauthenticated, `403` forbidden or bad CSRF, `404` not found, `409` conflict, `422` validation failure, `429` rate limited, `500` internal error and `503` external dependency unavailable.
5. List endpoints return `{"items":[...],"next_cursor":null}` and accept `limit` from 1 to 100. Filters are query parameters.
6. Mutating endpoints that can be retried accept an `Idempotency-Key` header. A repeated key returns the original result and creates no duplicate row.
7. No response contains `GOVAPI`, `ADAPI`, `OPENCODEAPI`, `SUPABASE_SECRET_KEY`, the app JWT signing secret, a password hash, a private storage key or a raw external response.
8. Cross-Company and cross-Candidate access returns HTTP 403 and never leaks whether the other object exists in a response body.

### 10.2 Application endpoints

#### Authentication, Company and membership

| Method | Path | Purpose | Required role | FR |
| --- | --- | --- | --- | --- |
| POST | `/api/v1/auth/register/candidate` | Self-register a Candidate | Anonymous | FR-001 |
| POST | `/api/v1/auth/login` | Authenticate any role | Anonymous | FR-002 |
| POST | `/api/v1/auth/logout` | Clear session and increment token version | Authenticated | FR-003 |
| GET | `/api/v1/auth/me` | Read current user, roles and membership | Authenticated | FR-011 |
| GET | `/api/v1/auth/csrf` | Issue a CSRF token for the current session | Authenticated | FR-004 |
| POST | `/api/v1/companies` | Register a Company profile | `COMPANY_ADMIN` | FR-008 |
| GET | `/api/v1/companies/{company_id}` | Read own Company profile | Active membership | FR-008 |
| POST | `/api/v1/companies/{company_id}/members` | Invite or approve an HR User | `COMPANY_ADMIN` of that Company | FR-009 |
| PATCH | `/api/v1/companies/{company_id}/members/{user_id}` | Set HR role or revoke membership | `COMPANY_ADMIN` of that Company | FR-009 |
| GET | `/api/v1/companies/{company_id}/members` | List Company HR Users | Active membership | FR-009 |

#### Candidate and Offer

| Method | Path | Purpose | Required role | FR |
| --- | --- | --- | --- | --- |
| POST | `/api/v1/offers/structured` | Submit structured Offer fields | Candidate | FR-014, FR-015 |
| POST | `/api/v1/offers/ingest` | Upload a document under document-analysis Consent | Candidate | FR-016 |
| GET | `/api/v1/offers` | List owned Offers | Candidate | FR-013 |
| GET | `/api/v1/offers/{offer_id}` | Read owned Offer | Owning Candidate or issuing HR | FR-019, FR-029 |
| GET | `/api/v1/offers/{offer_id}/verification` | Read Verification Passport | Owning Candidate or consented HR | FR-055 |
| GET | `/api/v1/offers/{offer_id}/evidence` | Read Evidence rows and limitations | Owning Candidate, Reviewer, Admin | FR-045, FR-056 |
| GET | `/api/v1/offers/{offer_id}/versions` | Read Offer versions | Owning Candidate or issuing HR | FR-023 |
| POST | `/api/v1/offers/{offer_id}/consents` | Create, approve, deny or revoke Consent; action in body | Candidate for decisions, HR for requests | FR-060 to FR-065 |
| GET | `/api/v1/offers/{offer_id}/consents` | List Consents and grants for the Offer | Owning Candidate or named HR for own grants | FR-061 to FR-068 |
| POST | `/api/v1/offers/{offer_id}/verification-request` | Start Company Confirmation | Owning Candidate | FR-050, FR-062 |
| GET | `/api/v1/offers/{offer_id}/verification-request` | Read request state | Owning Candidate or issuing HR | FR-030 |
| POST | `/api/v1/offers/{offer_id}/lifecycle` | Record a lifecycle event | Owning Candidate or issuing HR | FR-020, FR-034 |
| GET | `/api/v1/offers/{offer_id}/lifecycle` | Read lifecycle history | Owning Candidate or issuing HR | FR-074 |
| POST | `/api/v1/offers/{offer_id}/fraud-report` | Submit a Fraud Report | Candidate, HR or Reviewer | FR-076 |
| GET | `/api/v1/offers/{offer_id}/documents/{document_id}/download` | Download a private document | Owning Candidate, assigned Reviewer, Admin | FR-016, FR-057 |
| POST | `/api/v1/offers/{offer_id}/documents/{document_id}/quote` | Show ADAPI credits before extraction | Owning Candidate | FR-017 |
| POST | `/api/v1/offers/{offer_id}/documents/{document_id}/extract` | Start ADAPI extraction and LLM mapping | Owning Candidate | FR-036 to FR-039 |
| PATCH | `/api/v1/offers/{offer_id}/documents/{document_id}/fields` | Accept, correct or remove extracted fields | Owning Candidate | FR-018 |

#### HR and Company operations

| Method | Path | Purpose | Required role | FR |
| --- | --- | --- | --- | --- |
| POST | `/api/v1/companies/{company_id}/offers` | Issue Offer and create OfferTrust ID | Issuer or Company Admin of that Company | FR-025 to FR-027 |
| GET | `/api/v1/companies/{company_id}/offers` | List Company Offers | Active membership of that Company | FR-029 |
| GET | `/api/v1/companies/{company_id}/offers/{offer_id}` | Read a Company Offer | Active membership of that Company | FR-029 |
| POST | `/api/v1/companies/{company_id}/offers/{offer_id}/versions` | Create a revised issuance record | Issuer or Company Admin of that Company | FR-033 |
| GET | `/api/v1/verification-requests` | List requests for the HR Company | Active HR membership | FR-030 |
| POST | `/api/v1/verification-requests/{request_id}/respond` | Confirm, partially confirm, deny or state inability | Active HR membership of recipient Company | FR-031 |
| GET | `/api/v1/consent-requests` | List consent requests naming the HR User | Active HR membership | FR-063 |

#### Reviewer, Admin and notifications

| Method | Path | Purpose | Required role | FR |
| --- | --- | --- | --- | --- |
| GET | `/api/v1/reviews` | List Offer review cases | Reviewer | FR-086 |
| GET | `/api/v1/reviews/{review_id}` | Read case Evidence side by side | Reviewer | FR-088 |
| POST | `/api/v1/reviews/{review_id}/decision` | Record `CLEARED` or `REJECTED` with reason | Reviewer | FR-087 |
| GET | `/api/v1/fraud-cases` | List Fraud Cases | Assigned Reviewer, Admin for metadata | FR-084 |
| GET | `/api/v1/fraud-cases/{case_id}` | Read case details | Assigned Reviewer | FR-077 |
| POST | `/api/v1/fraud-cases/{case_id}/appeal` | File an appeal | Affected party, Reviewer for record | FR-081 |
| POST | `/api/v1/fraud-cases/{case_id}/decision` | Record finding or appeal outcome | Assigned Reviewer | FR-078, FR-081 |
| GET | `/api/v1/admin/registry-findings` | Read restricted registry | Reviewer for assigned cases, Admin for metadata | FR-084 |
| GET | `/api/v1/admin/audit-logs` | Query Audit Log | Platform Admin | FR-089 |
| GET | `/api/v1/admin/users` | List accounts and roles | Platform Admin | FR-090 |
| PATCH | `/api/v1/admin/users/{user_id}` | Activate or deactivate an account | Platform Admin | FR-090, FR-012 |
| GET | `/api/v1/notifications` | List in-app notifications | Authenticated | FR-099 |
| PATCH | `/api/v1/notifications/{notification_id}/read` | Set read state | Owning user | FR-104 |
| GET | `/api/v1/health` | Local liveness and dependency state summary | Anonymous, no sensitive fields | Section 13.3 |

### 10.3 Representative payload contracts

**Structured Offer submission**

```json
{
  "company_legal_name": "Acme Technologies",
  "cin": "U72900MP2020PTC123456",
  "website": "acmetech.example",
  "hr_email": "priya@acmetech.example",
  "job_title": "Software Engineer",
  "department": "Engineering",
  "currency": "INR",
  "ctc": "1200000.00",
  "fixed": "1000000.00",
  "variable": "200000.00",
  "issue_date": "2026-11-29",
  "acceptance_deadline": "2026-12-10",
  "joining_date": "2026-12-15"
}
```

Amounts arrive as JSON strings to preserve decimal precision and are converted to integer minor units before storage.

**Passport response shape**

```json
{
  "offer_trust_id": "OT-2026-000001",
  "status": {
    "authenticity": "VERIFIED",
    "lifecycle": "OFFERED",
    "processing": "COMPLETED"
  },
  "fields": [
    {
      "field": "CIN",
      "submitted_value": "U72900MP2020PTC123456",
      "result": "PASSED",
      "source": "GOVAPI snapshot",
      "checked_at": "2026-11-29T10:42:00Z",
      "limitation": "Dated snapshot; does not prove offer issuance"
    }
  ],
  "unverified": [
    {
      "field": "GSTIN",
      "result": "NOT_CHECKED",
      "source": "Company confirmation",
      "limitation": "Not available from the company-master dataset"
    }
  ]
}
```

**Verification response**

```json
{
  "decision": "PARTIALLY_CONFIRMED",
  "confirmed_fields": ["candidate_name", "role", "issue_date"],
  "denied_fields": [],
  "withheld_fields": ["ctc", "fixed", "variable"],
  "reason": "Compensation not disclosed by the responding HR user."
}
```

A `denied_fields` entry or a full denial requires a non-empty `reason`.

**Consent decision**

```json
{
  "action": "APPROVE",
  "approved_fields": ["company_legal_name", "ctc"],
  "purpose": "Compensation comparison",
  "expires_at": "2026-12-01T10:44:00Z"
}
```

**Strict JSON contract for LLM mapping**

```json
{
  "fields": {
    "company_legal_name": "Acme Technologies",
    "job_title": "Software Engineer",
    "currency": "INR",
    "ctc": "1200000.00"
  },
  "anomalies": [
    {"field": "ctc", "source_text": "12,00,000 per annum", "note": "Amount is annual, not monthly"}
  ]
}
```

Responses with unknown top-level keys, non-string money values or anomalies without `source_text` are rejected. The model name is added by the server, not trusted from the response.

### 10.4 External interfaces

| Dependency | Interface contract | Credential | Timeout, retry, cache | Failure behavior |
| --- | --- | --- | --- | --- |
| GOVAPI company master | Dataset UUID `4dbe5667-7b6b-41d7-82af-211562424d9a`; query parameter `api-key`; exact case-sensitive filters such as CIN or CompanyName; paginated results; fields include CIN, CompanyName, category, class, registration date, registered address, status, state and industrial classification. | `GOVAPI` | 5 seconds; 2 retries; 24-hour cache keyed by exact filter string; 20-page cap. | Record `NOT_AVAILABLE` with source and time. Snapshot match cannot verify issuance; snapshot failure cannot block a matching issuance record. |
| ADAPI document ingestion | Server upload, preprocessing quote, then per-document extraction. Quote shows page count and credits before extraction. | `ADAPI` as `Authorization: Bearer <ADAPI>` | 10 seconds for upload and quote, 60 seconds for extraction; 2 retries; no result cache. | Ingestion state `FAILED`; no extracted values stored; structured entry remains primary path. |
| OpenCode inference | Base URL `https://opencode.ai/inference/openai/v1`; model `beam-free`, fallback `gpt-5-nano` only on 403 or 429; strict JSON schema from section 10.3. | `OPENCODEAPI` as `Authorization: Bearer <OPENCODEAPI>` | 15 seconds; one retry on network error only; no prompt cache. | Invalid JSON or total failure records `LLM_MAPPING` as `NOT_AVAILABLE`; no field invented; model actually used recorded. |
| `crt.sh` | Certificate-history query by submitted domain. | None | 10 seconds; 1 retry; 1-hour cache. | Timeout and no records are different Evidence results; no fraud verdict. |
| DNS | Resolve A and NS records for the submitted domain and HR email domain. | None | 3 seconds; 1 retry; 1-hour cache. | `NOT_AVAILABLE` recorded; no fraud verdict. |
| RDAP | HTTPS RDAP lookup for the submitted domain. | None | 5 seconds; 1 retry; 24-hour cache. | Malformed or absent response recorded as `NOT_AVAILABLE`; no fraud verdict. |
| Private document store | Local filesystem outside web root; random storage keys; authorized download through application endpoint only. | None | Local I/O; no network retry. | Failed write returns an error before any ingestion starts; no partial file is exposed. |
| Internal scheduler | Hourly expiry scan and startup scan for Offers past acceptance deadline and requests past verification window. | None | Runs in-process; each event idempotent by Offer and event type. | A missed run is recovered at next run or startup; no duplicate notification for the same event. |

### 10.5 Service ownership boundaries

| Service | Owns | Does not own |
| --- | --- | --- |
| Auth service | Users, password hashes, sessions, roles, memberships | Offer status, Evidence |
| Offer service | Offers, lifecycle actions, versions, issuance records | Authenticity Status, Consent decisions |
| Ingestion service | Structured entry, ADAPI ingestion, extraction provenance | Verification decisions |
| Evidence service | Snapshot checks, domain checks, document checks, LLM anomaly checks | Authenticity Status, reviewer findings |
| Decision engine | Authenticity Status and decision traces | Document bytes, Consent grants |
| Consent service | Permissions, grants, expiry, revocation checks | Offer fields, status |
| Fraud service | Reports, cases, findings, appeals | Authenticity Status |
| Audit service | Append-only events and correlation IDs | Business decisions |
| Notification service | In-app notifications and read state | Underlying event meaning |


## 11. UI/UX requirements

### 11.1 Design intent

OfferTrust is a verification workspace. On every screen the user can answer four questions without extra explanation: what needs attention, what the primary action is, what is verified or pending, and which source supports each claim. Operational screens contain no marketing copy.

### 11.2 Visual system

| Token | Value | Use |
| --- | --- | --- |
| Background | `#f7f6f2` warm off-white | Page background |
| Surface | `#fffefa` | Panels, tables, inputs |
| Primary text | `#171717` near-black | Headings and values |
| Secondary text | `#5f5f5a` neutral gray | Metadata, at least AA contrast |
| Border and soft fill | `#d7d5cd`, `#eeece5` | 1px borders, subtle fills |
| Accent | `#2d3b8f` deep indigo with `#fff` text | Primary actions and active navigation only |
| Verified | `#176b45` green | `VERIFIED` badge |
| Pending | `#8a5b00` amber | `PENDING_VERIFICATION`, `PARTIALLY_VERIFIED` badge |
| Rejected | `#a12b2b` red | `REJECTED` badge and destructive action |
| Unavailable | `#666` gray | `UNVERIFIABLE`, `NOT_AVAILABLE` badge |

Additional rules: system font stack; spacing scale 4, 8, 12, 16, 24 and 32 pixels; square to 8-pixel radii; no pill-shaped cards; no default drop shadows; shadows only for menus, dialogs and sticky action bars; motion only for progress and state changes; status always shows text plus color; no gradients, emoji, stock illustrations, fake charts, decorative cards, sparkle icons or AI badges.

### 11.3 Information hierarchy and components

1. Page title and role or Company context.
2. Primary action or current blocker.
3. Current state summary with the three status axes shown separately.
4. Detailed Evidence, offers or requests as compact rows and tables.
5. Secondary metadata and history in a right rail when width allows.

Offer cards are not the default component. Offers, Evidence and requests use compact tables because users compare fields and statuses. Evidence details open in a drawer on desktop and a full-screen sheet on mobile.

### 11.4 Screen inventory

| Screen | Required content and actions | Reference |
| --- | --- | --- |
| Login and registration | Distinct Candidate and HR sign-in entry points; role shown after auth; generic error; seeded Reviewer and Admin sign-in available in the local demo. | FR-001, FR-002 |
| Candidate dashboard work queue | Compact Offer rows with status, lifecycle, submitted date and next action; `All statuses` filter; search by company or OfferTrust ID; one primary `Submit offer` action; right rail `Needs your action`. | FR-013, FR-103 |
| Submit Offer | Two clearly labelled paths: `Enter details` recommended and `Upload document` optional. Structured fields from FR-014; required markers; `Review submission` and `Cancel`. | FR-014, FR-015, FR-035 |
| Upload and ADAPI quote | File picker, consent state, ADAPI quote with page count and credits, confirm or cancel, extraction progress, field-level review with value, source text, page, confidence and method. | FR-016 to FR-018 |
| Review submission | Key-value view of company, CIN, role, CTC, issue date and extraction method; visible `Not available` values; submit and back. | FR-015 |
| Verification Passport | Three status badges; `What is verified`, `What is not verified` and `Evidence` sections; per-field values, results, sources, times and limitations; `Share selected fields` and `Report issue`. | FR-055 to FR-059 |
| Consent inbox and review | Rows of HR, Company, fields, purpose, expiry and action; review screen shows purpose, expiry, field checkboxes, `Deny` and `Approve selected fields`. | FR-021, FR-060 to FR-068 |
| Reports and appeals | Report form with description and Evidence reference, list of own reports with state, appeal form with reason and Evidence. | FR-022, FR-076 to FR-081 |
| Candidate lifecycle | Accepted, declined and joined actions with confirmation and status explanation. | FR-020, FR-071 |
| HR Company dashboard | Incoming Verification Requests first, then Company Offers; primary `Issue offer`; no global Candidate search. | FR-024, FR-029, FR-030 |
| Issue Offer and preview | Form mirroring Candidate fields; preview of the exact fields that become the official issuance record; after submit show OfferTrust ID and link-sharing next step. | FR-025 to FR-028 |
| Verification request response | Offer ID, role, Company, issue date; checkbox per requested field; reason field for mismatch or denial; confirm, deny and unable-to-verify actions. | FR-030, FR-031 |
| HR consent view | Approved fields per Candidate with requester, purpose and expiry; denied and expired grants shown with their state. | FR-032, FR-063 |
| Reviewer queue and case decision | Conflict and Fraud Case rows; side-by-side original Offer, Evidence and prior decisions; decision selector cleared or rejected; mandatory reason. No fraud score surface. | FR-086 to FR-088 |
| Fraud case and appeal | Case state, Evidence, finding, reason, notification history and appeal outcome. | FR-077 to FR-085 |
| Admin access and Audit Log | Account activation, deactivation and role review; read-only Audit Log table with filters and export. | FR-089, FR-090 |
| Notifications inbox | Unread and read items with short title, timestamp, safe body and link to the subject workspace. | FR-099 to FR-104 |

### 11.5 Interaction and workflow rules

1. XState is used only for four workflows: document upload and ingestion, Verification Request, Consent and appeal. Other screens use ordinary React state and server query state.
2. Every transition in sections 8.4, 8.5, 8.6 and 8.8 has a visible state label. A user never sees a silent transition.
3. Async updates use a polite live region. The system announces status changes and validation results without moving focus unexpectedly.
4. Dialogs trap focus while open and return focus to the trigger on close.
5. Empty states explain the next action and contain exactly one primary button.
6. Missing data is rendered as `Not available`. A check that was not run is `Not checked`. These are never presented as a pass.
7. A shared field view shows only fields present in an active grant; other fields are omitted, not greyed out with the value intact.
8. Copy uses the canonical glossary terms. The word `Verified` is never used as a synonym for `Passport row passed` or for a Company with a snapshot match.

### 11.6 Responsive behavior

| Viewport | Layout |
| --- | --- |
| Desktop above 900 px | Left navigation rail when a workspace has more than four sections; otherwise top navigation. Work queue plus right rail. |
| Tablet 761 to 900 px | Rail collapses to icons with labels on focus. Two-column table areas stack where needed. |
| Mobile 760 px and below | Top bar, stacked offer rows, one primary action fixed at the bottom. Tables become stacked field rows with no horizontal scrolling. Evidence details become a full-screen sheet. |

The complete Candidate journey, including submission, Passport reading and Consent approval, works on mobile.

### 11.7 Accessibility acceptance criteria

1. WCAG 2.1 Level AA contrast is met for text, borders and status indicators.
2. Every action is reachable and operable by keyboard alone.
3. Visible focus indicator appears on every interactive element.
4. Labels sit above inputs and validation messages appear below the related input.
5. Status badges include a text label; color is never the only signal.
6. Tables use semantic headers; stacked mobile rows preserve field-name association.
7. Live regions announce asynchronous state changes politely.
8. Dialogs trap focus and restore it on close.
9. Clickable targets are at least 44 by 44 pixels on touch layouts.
10. Login, structured submission and Consent approval can be completed without a pointer.
11. `Not available` is spoken and displayed for missing data rather than omitted silently.

### 11.8 Required data states

Every data screen implements loading, empty, error, partial data, pending external check and unavailable source states. An error names the failed action and offers a retry or the structured-entry alternative. A pending external check explains which authority was contacted and when the request expires. An unavailable source states the source name and retrieval time without a fraud verdict.

### 11.9 Prototype relationship

`prototype/offertrust-uiux.html` is a clickable in-memory prototype with no API calls. It is the reference for information architecture, wording and interaction order, not for production data or decisions. Production differs in these ways:

| Prototype behavior | Production behavior |
| --- | --- |
| Role cards log in instantly with seeded identity. | Real authentication through Supabase Auth and a signed app session cookie. |
| Offer matching runs in browser memory. | Deterministic decision engine writes status after checks and Evidence commit. |
| ADAPI quote text is simulated. | Real ADAPI quote with credits shown before extraction. |
| Evidence values and dates are seeded text. | Real adapter results with source references, retrieval times and limitations. |
| One generic status per row. | Three status axes plus separate Review Flags. |
| State resets on sign out. | SQLite persists Offers, Evidence, Consents, cases and Audit Log. |

### 11.10 UI acceptance criteria

1. A Candidate can submit an Offer and understand its Passport in under two minutes.
2. An HR User can issue an Offer and respond to a Verification Request without training.
3. Every status has a plain-language explanation in the UI.
4. Every verification field has a source, time and limitation.
5. Consent is explicit, field-level and time-limited.
6. No confidential value appears without authorization.
7. Mobile supports the complete Candidate journey.
8. Keyboard-only completion is possible for login, submission and Consent.
9. Anti-slop checklist passes: no gradient hero, emoji, generic welcome filler, decision-free metric cards, marketing copy, fake analytics, excessive rounded cards or animation that delays reading.
10. Screens use tokens in section 11.2 and do not introduce a second accent color.


## 12. Security and privacy requirements

### 12.1 Authentication controls

| Control | Requirement |
| --- | --- |
| Password storage | Supabase Auth owns password hashing, confirmation and reset. OfferTrust stores no password hashes. |
| Password policy | Minimum 12 characters, at least one letter and one digit; no maximum shorter than 128 bytes. |
| Session | Signed JWT in `offertrust_session` cookie; `HttpOnly`, `SameSite=Lax`, `Secure` outside local development; 30-minute expiry; token version claim checked on every request. |
| CSRF | Separate token issued at login and `GET /auth/csrf`; required in `X-CSRF-Token` on every mutating cookie-authenticated request; rotated at login and logout. |
| Failed login | Generic error for unknown email and wrong password; 5 failures per 10 minutes per account and source address then HTTP 429 for the remaining window. |
| Logout and deactivation | Increment user `token_version`; existing JWTs stop working on the next request. |
| Secrets | `GOVAPI`, `ADAPI`, `OPENCODEAPI`, Supabase URL/keys/JWKS URL and the app JWT signing secret are read from `.env`; never included in API responses, logs, UI or the repository. |
| Transport | Local demo uses HTTP on loopback; deployment outside loopback must enable HTTPS before the `Secure` cookie flag is applied. |

### 12.2 Role-based access matrix

| Resource or action | Candidate | HR User | Company Admin | Reviewer | Platform Admin |
| --- | --- | --- | --- | --- | --- |
| Register Candidate account | Yes | No | No | No | No |
| Create Company profile | No | No | Yes | No | No |
| Manage HR membership in own Company | No | No | Yes | No | Deactivate user only |
| Submit own Offer | Yes | No | No | No | No |
| Issue Offer for own Company | No | Yes | Yes | No | No |
| Read own Offer or Passport | Yes | Yes, if issued by own Company | Yes, if issued by own Company | Assigned case only | Metadata only |
| Read another Candidate's Offer | No | No | No | Assigned case only | Metadata only |
| Create or answer Verification Request | Create only | Answer for own Company | Answer for own Company | No | No |
| Decide compensation disclosure | Yes, for own Offer | No | No | No | No |
| Read another party's compensation | No | Only with active grant | Only with active grant | Assigned case only | No |
| Upload or download private document | Own Offer only | No, except own Company issuance link | Same as HR | Assigned case only | No |
| Record lifecycle event | Accepted, declined, joined | Withdrawn, joined for own Company | Same as HR | No | No |
| Set Authenticity Status | No | No | No | Only through reasoned decision | No |
| Read Audit Log | Own events summary only | Own Company events summary | Own Company events summary | Assigned case events | Yes |
| Read Fraud Registry | No | No | No | Assigned case only | Metadata only |
| Manage accounts | No | No | No | No | Yes |

### 12.3 Tenant and ownership enforcement

1. Every Offer query is constrained by `candidate_user_id` for Candidates or `company_id` for HR Users before any field projection.
2. A membership check is repeated on each HR request; a cached role value is never sufficient after revocation.
3. Cross-tenant IDs return HTTP 403 with a generic message; no response body reveals another tenant's name, Offer or document metadata.
4. Reviewer access is constrained to cases assigned to that Reviewer. Platform Admin access to audit metadata does not grant document or registry content access.
5. Direct object references are never signed tokens that a client can forge; all authorization is server-side.

### 12.4 Document and storage security

1. Accepted file types are the configured ADAPI-supported formats, with PDF enabled by default. Any other type is rejected before storage.
2. Maximum upload size is 10 MB. A larger file is rejected with a validation error.
3. Storage keys are random UUID values. Original filenames are metadata only and are never used as paths or URLs.
4. Private files are served through authorized download endpoints that repeat ownership or case-assignment checks.
5. Document text is untrusted input. LLM prompts treat extracted text as data and instruct strict JSON output; embedded instructions in a document are ignored and can be recorded as an anomaly with a cited span.
6. No antivirus service is part of the first build. Type, size, hash and metadata checks are the implemented document controls.
7. A document is sent to ADAPI only after document-analysis Consent is active, and only the file bytes plus the provider-required request fields leave the server.

### 12.5 Privacy requirements

1. Compensation is deny-by-default for HR. Consent is separate for document analysis, company contact and compensation sharing.
2. API responses omit ungranted fields entirely. UI hiding is not a substitute for server filtering.
3. Revocation stops future disclosure on the next authorization check; earlier disclosure events remain in the Audit Log.
4. Consent records show requester, fields, purpose and expiry to the Candidate before approval.
5. Passport responses never include original document bytes or internal reviewer notes.
6. The Fraud Registry is restricted, evidence-backed and not publicly searchable.
7. Application logs and Audit Logs redact passwords, tokens, API keys and raw document bytes.
8. Data collection is limited to Offer fields, identity needed for matching, Evidence needed for checks and audit events needed for accountability.
9. Personal data is not sent to external services except file bytes to ADAPI under Consent and domain strings to GOVAPI, `crt.sh`, DNS and RDAP for checks.
10. Seed data is labelled as demo data and is never used as authority for a real decision.

### 12.6 Threat mitigations

| Threat | Mitigation |
| --- | --- |
| Fake Offer letter | Authority rule: only issuance record or authenticated Company Confirmation can verify; document checks are supporting Evidence. |
| Credential stuffing or brute force | Supabase Auth protections plus generic app errors, failure counting and HTTP 429 after 5 failures in 10 minutes. |
| Session theft or cross-site mutation | HttpOnly signed cookie, `SameSite=Lax`, CSRF token, token version invalidation. |
| Cross-Company or cross-Candidate data access | Server-side ownership and membership checks on every endpoint. |
| Guessed private document URL | Random storage key, no static serving, authorized download endpoint. |
| API key exposure in browser or logs | Server-side adapters only; `.env` secrets; log redaction; response scans in validation. |
| Prompt injection in uploaded document | Extracted text is data, strict JSON schema, cited spans required, no tool execution from model output. |
| Automatic reputational harm from a false signal | No automatic registry finding; reasoned Reviewer decision, notification and appeal. |
| Audit tampering | Append-only events with no update or delete endpoint. |


## 13. Non-functional requirements

### 13.1 Performance

| ID | Requirement |
| --- | --- |
| NFR-P-01 | Local API endpoints for login, list and single-record reads return p95 under 500 ms with 5 concurrent demo users. |
| NFR-P-02 | Passport generation returns p95 under 1 second when Evidence is cached, and under 3 seconds when uncached external calls are required. |
| NFR-P-03 | Structured submission from first input to review screen is completable in under 2 minutes for a typical Offer; no external call blocks the form. |
| NFR-P-04 | External call timeouts follow section 10.4: GOVAPI 5 s, ADAPI quote 10 s, ADAPI extraction 60 s, OpenCode 15 s, `crt.sh` 10 s, DNS 3 s, RDAP 5 s. |
| NFR-P-05 | List endpoints return at most 100 items per page and use cursor pagination for larger sets. |
| NFR-P-06 | A document upload of 10 MB is accepted and hashed before any provider call starts. |
| NFR-P-07 | The expiry and timeout scan processes all open Offers and requests in one run without blocking interactive requests. |

### 13.2 Reliability and availability

| ID | Requirement |
| --- | --- |
| NFR-R-01 | Evidence and checks are committed before a decision writes Authenticity Status. A partial failure leaves status unchanged and Processing Status `FAILED`. |
| NFR-R-02 | External adapters use bounded retries from section 10.4 and cache successful responses for the durations in section 10.4. |
| NFR-R-03 | Idempotency keys prevent duplicate issuance, response and decision rows on retry. |
| NFR-R-04 | A failed provider never produces a fraud verdict, an invented field or a status flip by itself. |
| NFR-R-05 | SQLite runs in write-ahead log mode for the local demo. The database file and private store are the recoverable unit; an operator copies both together. |
| NFR-R-06 | Application startup runs the expiry and timeout scan so missed scheduled events from downtime are applied exactly once per event type. |
| NFR-R-07 | `/api/v1/health` reports application liveness and configured dependency reachability without secrets or personal data. |
| NFR-R-08 | The Enrolled Company verification path remains functional when GOVAPI, ADAPI, OpenCode, `crt.sh`, DNS and RDAP are all unavailable, as long as structured entry and the issuance record are available. |
| NFR-R-09 | An expired session requires a new login and does not corrupt the in-progress draft; the draft is not persisted with the session cookie. |
| NFR-R-10 | Single-instance local availability is the target. No multi-region or cluster behavior is claimed for the first build. |

### 13.3 Accessibility, compatibility and operations

| ID | Requirement |
| --- | --- |
| NFR-A-01 | WCAG 2.1 Level AA acceptance criteria in section 11.7 pass before the build is accepted. |
| NFR-A-02 | The UI works in the two most recent stable versions of Chrome, Firefox, Safari and Edge on desktop, and in current iOS Safari and Android Chrome at 360 px width. |
| NFR-A-03 | Local toolchain targets are Python 3.12 or later and Node.js 20 or later, matching the approved FastAPI and Vite stack. |
| NFR-A-04 | All APIs expose validation errors with field names so the UI can place messages below inputs. |
| NFR-A-05 | Structured application logs include correlation ID, actor, action and outcome; they exclude secrets and document content. |
| NFR-A-06 | OpenAPI documentation is generated from FastAPI routes and matches the endpoint table in section 10.2. |
| NFR-A-07 | Alembic migrations are reversible in the local demo and applied before the application serves requests. |
| NFR-A-08 | Money renders with Indian digit grouping by default; API values remain machine-readable decimal strings or integer minor units. |
| NFR-A-09 | Dates render in a readable form in the UI and remain ISO 8601 in APIs and storage. |
| NFR-A-10 | No built-in translation layer is required; all copy is English and follows the glossary. |

---

## 14. External dependencies and failure behavior

### 14.1 Dependency summary

| Dependency | Used for | Required for core app | Key in `.env` | Approved decision |
| --- | --- | --- | --- | --- |
| GOVAPI data.gov.in company-master snapshot | Company Identity Evidence | No | `GOVAPI` | Snapshot evidence only; not live MCA21. |
| ADAPI via Adaption SDK | Optional document ingestion | No | `ADAPI` | Only ingestion provider; no in-house OCR or PDF-to-text. |
| OpenCode inference | Field mapping and anomaly explanation | No | `OPENCODEAPI` | `beam-free` first; `gpt-5-nano` fallback on 403 or 429 only. |
| `crt.sh` | Certificate-history Evidence | No | None | Supporting Evidence only. |
| DNS and RDAP | Domain corroboration Evidence | No | None | Supporting Evidence only. |
| Supabase Postgres and Storage | Deployment persistence | Yes | `DATABASE_URL` and bucket settings | Approved deployment target. |

### 14.2 Failure behavior by dependency

**GOVAPI.** The adapter sends the dataset UUID, exact case-sensitive filter values and pagination parameters, with the key in `api-key`. On timeout, malformed response, HTTP error or exhausted retries, it writes `COMPANY_IDENTITY_SNAPSHOT` with `NOT_AVAILABLE`, the source name, the attempted filter and the retrieval time. It does not normalize the filter, guess a company or create a Review Flag. A GOVAPI failure cannot produce `VERIFIED`, `REJECTED` or a finding. A matching issuance record can still produce `VERIFIED` through R1 without snapshot Evidence. For a Non-Enrolled Company, the missing snapshot is shown as a limitation and Company Confirmation remains the authority path.

**ADAPI.** The adapter requests a quote before extraction and displays credits to the user. If upload, quote or extraction fails, the ingestion state becomes `FAILED`, the reason is shown, and no extracted value is stored. The user can switch to structured entry at any point without losing the draft. There is no local OCR fallback and no invented extraction.

**OpenCode inference.** `beam-free` is called first. A live strict-JSON test on 29 November 2026 returned `429 FreeUsageLimitError`; therefore fallback to `gpt-5-nano` is expected and is triggered only by HTTP 403 or 429. Other errors, invalid JSON, unknown keys and anomalies without a cited source span do not trigger fallback and are recorded as failed mapping. The model actually used, schema version, retrieval time and raw response reference are stored as Evidence. Model output never sets Authenticity Status and never creates registry findings.

**`crt.sh`, DNS and RDAP.** Timeout, no records, malformed response and a positive match are four different recorded results. A failure writes `NOT_AVAILABLE` with source and time. No failure creates a Review Flag by itself and no result alone verifies or rejects an Offer.

**Private local store.** A failed write aborts ingestion before any external call. A failed download authorization returns HTTP 403 and writes an audit event. Files are never exposed through a static web route.

**All providers unavailable.** Candidate self-registration, HR login, Company membership management, structured entry, Enrolled Company issuance, offline-safe structured issuance matching, Consent records, lifecycle events, in-app notifications, Audit Log and the restricted registry remain functional. Only supporting Evidence and optional ingestion are reduced.


## 15. Validation and acceptance criteria

### 15.1 Demo scenario A — Enrolled Company

| Check | Steps | Expected result |
| --- | --- | --- |
| VAL-001 | Register Company, run snapshot check, approve an HR Issuer. | Company profile stores CIN and snapshot date; Evidence states that the snapshot is not issuance proof; HR membership active for one Company. |
| VAL-002 | HR issues an Offer from structured entry and confirms the preview. | `OT-YYYY-NNNNNN` created; issuance record version 1 exists; Lifecycle `OFFERED`; Authenticity `PENDING_VERIFICATION`. |
| VAL-003 | Candidate submits the same authority-critical and compensation fields. | Decision engine applies R1; Authenticity `VERIFIED`; decision trace names the issuance version; Processing `COMPLETED`. |
| VAL-004 | Open the Verification Passport. | Verified section names company identity, issuance, Candidate match and compensation; unverified section names unchecked fields; each row has source and time. |
| VAL-005 | HR requests CTC, Candidate approves, HR opens the shared view. | HR sees only approved fields; disclosure event records grant, requester, fields and time; unapproved fields are absent from the response. |

### 15.2 Demo scenario B — Non-Enrolled Company

| Check | Steps | Expected result |
| --- | --- | --- |
| VAL-006 | Candidate self-registers and submits structured Offer fields. | Offer created with `PENDING_VERIFICATION`; no authority match exists. |
| VAL-007 | Public and document checks run. | GOVAPI, DNS, RDAP, `crt.sh` and document Evidence carry source, time and limitations; no status changes from these alone. |
| VAL-008 | Candidate attempts a Verification Request before company-contact Consent. | Request creation is rejected; after approval it is `AWAITING_RESPONSE`. |
| VAL-009 | HR at the responding Company opens the request. | Only requested fields appear; compensation is `Not available` without a grant. |
| VAL-010 | HR confirms all requested fields, then a second fixture confirms only a subset. | All confirmed → `VERIFIED` by R2; partial → `PARTIALLY_VERIFIED` by R3; Passport names unconfirmed fields. |
| VAL-011 | No response for the configured window. | Authenticity `UNVERIFIABLE` by R6; notification says non-response is not denial; no fraud verdict. |
| VAL-012 | HR denies with reason. | Review Flag opens; status stays `PENDING_VERIFICATION`; only a Reviewer decision can set `REJECTED`. |

### 15.3 Decision fixture acceptance

| Fixture from `docs/design/test-scenarios.md` | Expected Authenticity | Expected flag or side effect |
| --- | --- | --- |
| Authenticated issuance record matches required fields | `VERIFIED` | No Review Flag |
| Issuance record matches but uploaded Candidate differs | `PENDING_VERIFICATION` | Review Flag |
| Authenticated confirmation confirms required fields | `VERIFIED` | No Review Flag |
| Confirmation confirms Offer but withholds compensation | `PARTIALLY_VERIFIED` | Passport names withheld fields |
| Authenticated denial awaits review | `PENDING_VERIFICATION` | Review Flag |
| Reviewer records reliable denial finding | `REJECTED` | Reason and Evidence required |
| No response after timeout | `UNVERIFIABLE` | Timeout trace recorded |
| `crt.sh` timeout or no records | Unchanged | No fraud verdict |
| Same Offer ID across Candidates | Unchanged | Review Flag, no registry write |
| Verified Offer later expires | `VERIFIED` | Lifecycle `EXPIRED` |
| Verified Offer later withdrawn | `VERIFIED` | Lifecycle `WITHDRAWN`, history preserved |

### 15.4 Security and privacy acceptance

| Check | Method | Expected result |
| --- | --- | --- |
| VAL-013 | Attempt cross-Company HR read and cross-Candidate Offer read by API. | HTTP 403 in both cases; no other tenant's data in the response. |
| VAL-014 | Request compensation without a grant, with an expired grant and with a revoked grant. | Field omitted in all three cases; denial events audited. |
| VAL-015 | Execute the full demo and inspect the Audit Log. | All events in FR-094 are present with actor, subject, reason and correlation ID. |
| VAL-016 | Submit a mutation without CSRF token and with a stale token after logout. | HTTP 403 for both. |
| VAL-017 | Scan source, API responses, UI and logs for key values and password hashes. | No secret, password hash or JWT is found. |
| VAL-018 | Guess a registry case ID as Candidate and as HR User. | HTTP 403; no finding or reason returned. |
| VAL-019 | Attempt to download a document by guessing a storage key. | HTTP 403 or 404 with no file content. |
| VAL-020 | Attempt 6 failed logins in 10 minutes. | Sixth attempt returns HTTP 429 and no session cookie. |

### 15.5 Failure-injection acceptance

| Check | Injected failure | Expected result |
| --- | --- | --- |
| VAL-021 | GOVAPI unavailable during Enrolled path. | `NOT_AVAILABLE` Evidence; issuance match still yields `VERIFIED`. |
| VAL-022 | ADAPI quote or extraction fails. | Ingestion state `FAILED`, field review shows no invented values, structured entry completes submission. |
| VAL-023 | `beam-free` returns 429. | `gpt-5-nano` used once, 403/429 reference retained, model recorded in Evidence. |
| VAL-024 | `beam-free` returns 500. | No fallback, mapping `NOT_AVAILABLE`, no invented fields. |
| VAL-025 | `crt.sh`, DNS and RDAP all fail. | Three distinct `NOT_AVAILABLE` Evidence rows; no fraud verdict or Review Flag. |
| VAL-026 | Two uploads with identical bytes. | Exact duplicate Review Flag; no automatic status change or registry finding. |
| VAL-027 | LLM emits an anomaly with no cited source span. | Mapping rejected as failed; anomaly not shown as Evidence. |
| VAL-028 | External providers all unavailable. | Auth, Company setup, structured entry, issuance matching, Consent, lifecycle, notifications and audit still work. |

### 15.6 UI and accessibility acceptance

| Check | Expected result |
| --- | --- |
| VAL-029 | A new Candidate submits an Offer and reads the Passport in under two minutes without coaching. |
| VAL-030 | A new HR User issues an Offer and answers a Verification Request without coaching. |
| VAL-031 | Login, structured submission and Consent approval are completed with keyboard only. |
| VAL-032 | Status badges include text; contrast meets WCAG 2.1 AA; focus is visible on every control. |
| VAL-033 | Mobile at 360 px completes the Candidate journey with stacked rows and no horizontal scrolling. |
| VAL-034 | Loading, empty, error, partial, pending and unavailable states appear on each data screen where applicable. |
| VAL-035 | Anti-slop checklist in section 11.10 passes on every implemented screen. |
| VAL-036 | Missing data appears as `Not available`; unchecked checks appear as `Not checked`. |

### 15.7 Data, API and performance acceptance

| Check | Expected result |
| --- | --- |
| VAL-037 | Baseline Alembic migration creates all tables in section 9.3 on an empty Supabase Postgres database and on the local SQLite fallback. |
| VAL-038 | `INR 12,00,000` with fixed `10,00,000` and variable `2,00,000` passes arithmetic; a 1-rupee difference produces `FAILED` and Review Flag. |
| VAL-039 | Repeating an issuance, response or decision POST with the same idempotency key creates no duplicate row. |
| VAL-040 | Audit rows cannot be updated or deleted through any endpoint. |
| VAL-041 | Passport, Evidence and model provenance show the model actually used and the retrieval time. |
| VAL-042 | p95 targets in NFR-P-01 and NFR-P-02 are met with 5 concurrent demo users. |
| VAL-043 | Startup after downtime applies expiry and timeout events exactly once per Offer and request. |
| VAL-044 | OpenAPI documentation matches the endpoint table in section 10.2. |

### 15.8 Definition of done

The build is accepted when: both demo paths reach the expected statuses; all decision fixtures pass; all security, failure-injection, UI, accessibility and data checks pass; no out-of-scope feature has been added without a change-log entry; all secrets remain outside source and responses; and this SRS has been updated for any approved change made during implementation.


## 16. Traceability matrix

### 16.1 Problem statement to requirements

| `Readme.md` feature or statement | Requirement IDs | Validation IDs | Implementation note |
| --- | --- | --- | --- |
| Students can view verified offers released by participating companies and HR professionals. | FR-013, FR-019, FR-024, FR-025, FR-055, FR-091, FR-099 | VAL-001, VAL-003, VAL-004, VAL-029 | Viewing is per owned Offer or explicit share, not a public directory. |
| HR professionals can check whether a candidate holds another offer and view its verified compensation, subject to candidate consent. | FR-024, FR-029, FR-030, FR-032, FR-060, FR-063 to FR-068 | VAL-005, VAL-013, VAL-014 | Compensation is deny-by-default and filtered server-side. |
| Companies can maintain authentic records of the offers they issue. | FR-008, FR-025 to FR-027, FR-033 | VAL-002, VAL-037 | Issuance records are versioned and append-only. |
| Fake offer letters and misleading recruitment information can be identified and prevented. | FR-041 to FR-054, FR-076 | VAL-004, VAL-011, VAL-025, VAL-026 | Detection produces Evidence and Review Flags; authority rules prevent false verification. |
| A blacklist mechanism can flag candidates, HR professionals or companies involved in verified fraud. | FR-076 to FR-085 | VAL-018, VAL-012 | Implemented as a restricted, evidence-backed registry with review and appeal, per ADR 0004. |
| Candidate Portal: registration and profile. | FR-001, FR-002, FR-011, FR-023 | VAL-006, VAL-013 | Self-registration required; profile email is the account identity. |
| Candidate Portal: upload offer letters. | FR-016 to FR-018, FR-036, FR-061 | VAL-022, VAL-031 | Optional ADAPI ingestion; no in-house OCR. |
| Candidate Portal: view verified offers (company, role, CTC, fixed, variable, status). | FR-013, FR-019, FR-055, FR-056 | VAL-004, VAL-029 | Passport shows all field-level results and limitations. |
| Candidate Portal: track status (`Offered`, `Accepted`, `Declined`, `Withdrawn`, `Joined`). | FR-069 to FR-075 | VAL-041, VAL-043 | Stored as Lifecycle Status, separate from authenticity. |
| Candidate Portal: control what HR can see. | FR-060 to FR-068 | VAL-005, VAL-014 | Three Consent purposes, field-level and time-limited. |
| Candidate Portal: notifications on verification or updates. | FR-099 to FR-104 | VAL-001, VAL-015 | In-app only; no external delivery dependency. |
| HR and Company Portal: organization verification. | FR-008, FR-040, FR-041 | VAL-001, VAL-021 | GOVAPI snapshot Evidence with explicit snapshot caveat. |
| HR and Company Portal: issue official offer letters. | FR-025 to FR-028 | VAL-002, VAL-030 | Structured entry creates the authoritative issuance record and OfferTrust ID. |
| HR and Company Portal: verify candidate-submitted letters. | FR-030, FR-031, FR-047, FR-048 | VAL-003, VAL-010 | Verification checks the Offer against issuance or Company Confirmation. |
| HR and Company Portal: check if a candidate holds another offer. | FR-024, FR-029, FR-032, FR-066 | VAL-013, VAL-014 | Scoped to the HR User's Company and consented fields. |
| HR and Company Portal: view authorized compensation details. | FR-032, FR-063 to FR-068 | VAL-005, VAL-014 | Hidden by default; disclosure audited. |
| HR and Company Portal: track and update offer status. | FR-034, FR-069 to FR-075 | VAL-041, VAL-043 | Lifecycle changes never rewrite authenticity history. |
| Offer Verification System: document authenticity and HR or company identity verification. | FR-004, FR-008, FR-009, FR-043, FR-045 | VAL-001, VAL-004, VAL-019 | Document checks are supporting; identity comes from authenticated sessions and membership. |
| Offer Verification System: unique offer ID. | FR-027 | VAL-002, VAL-037 | `OT-YYYY-NNNNNN`, immutable and unique. |
| Offer Verification System: duplicate offer detection. | FR-044, FR-083 | VAL-026 | SHA-256 and normalized text produce Review Flags only. |
| Offer Verification System: statuses (`Verified`, `Pending Verification`, `Rejected`, `Expired`). | FR-046 to FR-054, FR-069 to FR-073 | VAL-003, VAL-010 to VAL-012, VAL-041 | Five authenticity values and six lifecycle values on separate axes. |
| Offer Verification System: digital audit trail. | FR-093 to FR-098 | VAL-015, VAL-040 | Append-only events with decision traces. |
| Transparency Dashboard: verified offers by company and role. | FR-013, FR-029, FR-055 | VAL-004, VAL-029 | Available in authorized work queues; no public exposure. |
| Transparency Dashboard: compensation comparison for candidates. | FR-019, FR-055, FR-060 to FR-068 | VAL-004, VAL-005, VAL-014 | Field-level sharing gives comparison data; no fake charts. |
| Transparency Dashboard: dashboard for placement coordinators and admins. | FR-086 to FR-092 | VAL-012, VAL-015 | Review and Admin workspaces with queues and Audit Log. |
| Transparency Dashboard: no public exposure of confidential data. | FR-010, FR-032, FR-057, FR-084 | VAL-013, VAL-018, VAL-019 | Server-side authorization and restricted registry. |
| Fraud Reporting: report fake or misleading offers. | FR-022, FR-076 | VAL-012, VAL-015 | Report starts as allegation. |
| Fraud Reporting: investigation and review before blacklisting. | FR-077 to FR-080, FR-082 | VAL-018, VAL-025 | Reviewer, Evidence and reason required before a finding. |
| Fraud Reporting: appeals and explanations. | FR-081, FR-085 | VAL-012 | 30-day appeal window, reassessment and outcome recorded. |
| Fraud Reporting: records of decisions and reasons. | FR-078, FR-093 | VAL-015, VAL-040 | Findings, reasons and audit events are retained. |
| Expected Solution: functional web application for the complete workflow. | FR-001 to FR-106, sections 10 and 11 | VAL-001 to VAL-044 | Documented implementation scope with no code deferred. |
| Expected Solution: secure authentication and role-based access. | FR-001 to FR-012, FR-089, FR-090, section 12 | VAL-013, VAL-016, VAL-020 | Supabase Auth, signed HttpOnly app cookie, CSRF, server-side RBAC. |
| Expected Solution: candidate, HR, company and administrator dashboards. | FR-013, FR-024, FR-086, FR-089 | VAL-029, VAL-030 | Screen inventory in section 11.4. |
| Expected Solution: offer-letter upload and verification. | FR-014 to FR-018, FR-046 to FR-054 | VAL-003, VAL-022 | Structured entry primary; ADAPI optional. |
| Expected Solution: verified offer tracking and transparency features. | FR-019, FR-055 to FR-059, FR-069 to FR-075 | VAL-004, VAL-041 | Passport plus lifecycle history. |
| Expected Solution: fraud reporting and blacklist management. | FR-076 to FR-085 | VAL-018 | Restricted registry instead of automatic public blacklist. |
| Expected Solution: secure storage of sensitive documents. | FR-016, FR-057, section 12.4 | VAL-019 | Private local store, random keys, authorized download. |
| Expected Solution: simple, user-friendly interface. | Section 11 | VAL-029 to VAL-036 | Evidence-first workspace with accessibility acceptance criteria. |
| Innovation: AI-based offer-letter fraud detection. | FR-037 to FR-039, FR-053 | VAL-023, VAL-024, VAL-027 | Anomaly explanation only; never a verdict. |
| Innovation: OCR extraction of salary and company details. | FR-017, FR-018, FR-036 | VAL-022 | ADAPI extraction, credit quote and field review; no in-house OCR. |
| Innovation: digital signatures and document verification. | FR-043 | VAL-004, VAL-025 | Supporting Evidence or Review Flag only. |
| Innovation: blockchain-based immutable verification records. | Section 2.5 | Not applicable | Explicitly out of scope. |
| Innovation: automated duplicate offer detection. | FR-044 | VAL-026 | Implemented with Review Flag outcome. |
| Innovation: recruitment trends and compensation analytics. | FR-013, FR-029, FR-055 | VAL-004, VAL-035 | Only verified, authorized data is shown in compact rows; fake charts prohibited. |
| Expected Impact: trust, reduced fraud, informed hiring and better career choices. | FR-046 to FR-059, FR-060 to FR-068, FR-076 to FR-085, FR-093 to FR-098 | VAL-003 to VAL-005, VAL-012, VAL-015 | Achieved through authority rules, Passport transparency, Consent control, review and audit. |
| Judging: functionality, stack use, features and execution. | Sections 5, 10, 11, 13 to 15 | VAL-001 to VAL-044 | Completeness is measured by the validation suite in section 15. |

### 16.2 ADR and decision traceability

| Source decision | Requirements that implement it |
| --- | --- |
| ADR 0001 verification authority | FR-040 to FR-054, FR-087 |
| ADR 0002 API-first local stack and LLM fallback | FR-035 to FR-039, FR-105, sections 10 and 13 |
| ADR 0003 canonical status model | FR-069, FR-070, FR-046 to FR-054, section 8 |
| ADR 0004 restricted fraud registry | FR-076 to FR-085 |
| Approved UI/UX baseline | Section 11, FR-013, FR-024, FR-086 |
| Approved two-demo-path boundary | FR-025 to FR-031, FR-047 to FR-052, section 15.1 and 15.2 |

---

## Appendix A — Configuration constants

| Setting | Default or value | Source | Purpose |
| --- | --- | --- | --- |
| `GOVAPI` | Supplied locally | `.env` | data.gov.in API key sent as `api-key` query parameter |
| `ADAPI` | Supplied locally | `.env` | Adaption ingestion key sent as Bearer token |
| `OPENCODEAPI` | Supplied locally | `.env` | OpenCode inference key sent as Bearer token |
| JWT signing secret | Supplied locally | `.env` | Signs session JWTs |
| Seed privileged credentials | Supplied locally | `.env` or local seed configuration | Creates Reviewer and Platform Admin accounts |
| Session expiry | 30 minutes | Section 12.1 | Short-lived signed session |
| Supabase Auth | Project URL, publishable key, secret key and JWKS URL from `.env` | FR-005 | Identity and password ownership |
| Failed-login limit | 5 failures in 10 minutes | FR-006 | Rate limiting |
| Verification window | 7 calendar days | BR-044 | Time to `UNVERIFIABLE` |
| Late-response window | 30 calendar days | BR-046 | Late authoritative response acceptance |
| Appeal window | 30 calendar days | BR-038 | Time to appeal a finding |
| GOVAPI page cap | 20 pages | BR-015 | Bounded pagination |
| Upload size limit | 10 MB | FR-016, section 9.6 | Document validation |
| External timeouts | GOVAPI 5 s; ADAPI quote 10 s; ADAPI extraction 60 s; OpenCode 15 s; `crt.sh` 10 s; DNS 3 s; RDAP 5 s | Section 10.4 | Bounded waiting |
| External retries | 2 retries for GOVAPI and ADAPI; 1 retry for `crt.sh`, DNS and RDAP; 1 network retry for OpenCode | BR-043, section 10.4 | Bounded retries |
| Cache durations | GOVAPI 24 h; `crt.sh` 1 h; DNS 1 h; RDAP 24 h | Section 10.4 | Reduced external load |
| List page size | 100 maximum | Section 10.1 | Bounded responses |

## Appendix B — Canonical status display rules

| Status | Display text | Color token | Explanation shown in UI |
| --- | --- | --- | --- |
| `VERIFIED` | Verified | Green | An authoritative issuance record or Company Confirmation confirmed the required fields. |
| `PARTIALLY_VERIFIED` | Partially verified | Amber | Some required fields are confirmed; the Passport names the rest. |
| `PENDING_VERIFICATION` | Pending verification | Amber | An authoritative response is outstanding. Supporting Evidence is not authority. |
| `UNVERIFIABLE` | Unverifiable | Gray | The verification window closed without an authoritative response. This is not a denial. |
| `REJECTED` | Rejected | Red | A Reviewer recorded a reliable denial finding with a reason. |
| `EXPIRED` | Expired | Gray | The acceptance deadline passed. Authenticity is unchanged. |
| `NOT_AVAILABLE` | Not available | Gray | The source returned no usable result or was unavailable at the recorded time. |
| `NOT_CHECKED` | Not checked | Gray | The check was not run for this Offer. |

Review Flags appear as a separate `Needs review` marker with a text label. They never replace one of the statuses above.

## 19. Deployment and persistence decision
## 19. Deployment and persistence decision

Deployment target is not yet fixed. The requirement is that persisted Offers, Evidence, Consents, cases and Audit Logs survive backend restarts.

| Deployment shape | Database decision | File storage decision |
| --- | --- | --- |
| Local demo or offline fallback | SQLite at a configured path | Private directory on the same persistent volume |
| Deployed demo | Supabase Postgres through `DATABASE_URL` | Supabase Storage bucket |
| Multi-instance or public demo | Supabase Postgres with connection pooling | Supabase Storage bucket |

The application must not assume the repository directory is writable. Database and document paths come from settings. Deployment requires `DATABASE_URL` for Supabase Postgres and Supabase Storage bucket settings; without them, the app runs only in local SQLite/private-directory fallback mode.

Acceptance: on the selected deployment target, an Offer issued before a backend restart remains visible after the restart with its Evidence and Audit Log intact.

## 20. Supabase Auth decision

Supabase Auth is the identity provider for Candidate and HR login. Password storage, confirmation and reset belong to Supabase. OfferTrust stores `supabase_auth_user_id`, app roles and Company/Candidate ownership, then issues its own short-lived app JWT in an HttpOnly cookie. CSRF protection and server-side RBAC remain required.

The configured project has signup enabled and email confirmation enabled. The demo therefore uses seeded confirmed Candidate, HR, Reviewer and Admin users. HR self-registration remains disabled; a Company Admin creates HR membership after the Supabase user exists. `SUPABASE_SECRET_KEY` is server-only. `SUPABASE_PUBLISHABLE_KEY` is safe for normal auth calls. `SUPABASE_JWKS_URL` verifies Supabase-issued tokens when a bearer-token path is needed.

Supabase credentials currently available: URL, publishable key, secret key and JWKS URL. Auth is active. A SQLAlchemy connection string with the database password and a Supabase Storage bucket name are still required before deployed persistence can run.

## 21. Supabase Postgres connectivity status
## 21. Supabase Postgres connectivity status

Verified on 29 November 2026. `DIRECT_URL` connects as-is to Supabase PostgreSQL 17.12. `DATABASE_URL` also connects after removing the `pgbouncer=true` query parameter; psycopg rejects that parameter. Runtime settings must normalize `DATABASE_URL` by removing `pgbouncer` before passing it to SQLAlchemy. Alembic migrations use `DIRECT_URL` unchanged. Runtime uses the normalized pooled URL; migrations use the direct URL.

A Supabase Storage bucket name is still required before deployed document storage can run.

