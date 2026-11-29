# OfferTrust Software Requirements and Design (SRD)

## 1. Document control

| Field | Value |
| --- | --- |
| Document | `docs/design/SRD.md` |
| Title | OfferTrust Software Requirements and Design |
| Version | 1.0 |
| Date | 29 November 2026 |
| Status | Approved implementation baseline |
| Owner | OfferTrust build team |
| Scope | Local first build: two demo paths, Candidate and HR portals, Reviewer/Admin workspace, Verification Passport, consent, restricted fraud registry |
| Supersedes | No earlier SRD. This document turns the approved design pack into an implementation contract. |
| Source documents | `Readme.md`, `GLOSSARY.md`, `docs/design/overview.md`, `docs/design/spec.md`, `docs/design/flow.md`, `docs/design/data-model.md`, `docs/design/api-data.md`, `docs/design/uiux.md`, `docs/design/test-scenarios.md`, `docs/adr/0001-verification-authority.md`, `docs/adr/0002-api-first-stack-with-local-persistence.md`, `docs/adr/0003-canonical-status-model.md`, `docs/adr/0004-restricted-fraud-registry.md`, `prototype/offertrust-uiux.html` |
| Prototype | `prototype/offertrust-uiux.html` is a clickable in-memory prototype. It makes no API calls and is a UI reference only. |
| Review trigger | Any change to status vocabulary, verification authority, consent scope or registry access requires an ADR before this SRD is changed. |

### 1.1 Conventions

- Must, shall and must not describe acceptance requirements.
- `INR` amounts are stored as integer paise and displayed with Indian digit grouping.
- Timestamps are UTC ISO-8601 with `Z` suffix. Dates are `YYYY-MM-DD`.
- Identifiers are UUIDv4 strings except the human-readable `offer_trust_id` (`OT-YYYY-NNNNNN`) and similar display IDs.
- Field names use `snake_case` in APIs and database columns; UI labels follow `GLOSSARY.md`.
- Every endpoint under `/api/v1` returns JSON unless it is a document download.

### 1.2 Product boundary

OfferTrust verifies recruitment offers. It does not verify resumes, perform live MCA21 lookups, run an in-house OCR pipeline, issue public blacklists, or make automatic fraud findings. The vertical slice contains exactly two demo paths:

1. **Enrolled Company path**: an authenticated HR User issues an Offer, an official issuance record is saved, the Candidate submits matching fields, and the decision engine sets Authenticity Status `VERIFIED`.
2. **Non-Enrolled Company path**: the Candidate submits an Offer, supporting Evidence is collected, company-contact Consent is granted, a Verification Request is answered by an authenticated Company representative, and Authenticity Status stays `PENDING_VERIFICATION` until that answer arrives. Without an answer before expiry it becomes `UNVERIFIABLE`.

Explicitly out of scope: blockchain, custom fraud ML, ATS integrations, broad scraping, resume parsing, business-model logic, public registry search, digital-signature certification, near-duplicate image hashing, and automatic blacklisting.

---

## 2. Architecture overview

### 2.1 System context

```text
Browser (React + TypeScript + Vite)
   | HTTPS / JSON / CSRF header / HttpOnly session cookie
   v
FastAPI application (Python 3.11+)
   |--- API layer: routing, auth dependencies, Pydantic validation
   |--- Services: auth, offer, ingestion, evidence, decision, consent, fraud, audit
   |--- Repositories: SQLAlchemy 2 data access, tenant scoping
   |--- Rules: deterministic checks and decision ordering
   |--- Integrations: GOVAPI, ADAPI, crt.sh, DNS, RDAP, OpenCode
   |--- Workers: FastAPI BackgroundTasks / in-process queue
   |--- SQLite database (local file)
   `--- Private document store (local directory outside web root)
```

External services are called only from the backend. The browser never receives `GOVAPI`, `ADAPI` or `OPENCODEAPI` values. Evidence from external services is persisted before it is shown in a Verification Passport or used by the decision engine.

### 2.2 Trust boundaries

| Boundary | Control |
| --- | --- |
| Browser to API | Signed JWT in HttpOnly cookie, CSRF double-submit token, HTTPS in deployed environments, Pydantic input validation, in-process rate limits |
| API to database | SQLAlchemy parameter binding, repository-level tenant predicates, no raw SQL built from user input |
| API to document store | Random storage keys, directory permissions `0700`, downloads only through authorized endpoints |
| Backend to external APIs | Server-side secrets, fixed timeouts, bounded retries, response-size limits, per-source caches, no external result treated as verification authority |
| HR workspace to other tenants | Company membership check on every request; Candidate ownership check on every Offer read |
| Reviewer/Admin to registry | Case assignment and role checks; restricted registry never exposed through Candidate or HR endpoints |

### 2.3 Service boundaries

| Service | Owns | Does not own |
| --- | --- | --- |
| Auth service | Users, password hashes, roles, sessions, login throttling | Company membership authorization decisions for offers |
| Company service | Company profiles, GOVAPI snapshot refresh, HR memberships | Offer issuance content |
| Offer service | Offers, offer versions, lifecycle events, OfferTrust IDs | Authenticity Status changes |
| Ingestion service | Structured entry, ADAPI quote and extraction, extracted-field provenance | Verification decisions |
| Evidence service | GOVAPI snapshot checks, domain checks, document checks, LLM anomaly records, Evidence persistence | Status changes |
| Decision engine | Authenticity Status transitions and the reason for each transition | Fraud findings, lifecycle changes |
| Consent service | Consent requests, approvals, denials, revocations, compensation disclosure grants | Offer field values |
| Fraud service | Fraud Reports, review cases, findings, appeals, restricted registry | Automatic blacklisting |
| Audit service | Consequential action records and query API | Business decisions |
| Worker runner | Queued processing of ingestion and evidence jobs | Authorization; workers receive already-authorized job IDs only |

Only the decision engine writes `offers.authenticity_status`. Only the Offer service writes `offers.lifecycle_status`. Only workers write `offers.processing_status` through the job runner. Review flags are records in `review_flags` and never replace a status value.

### 2.4 Request flows

**Enrolled Company path**

```text
HR login -> company membership check -> POST /companies/{id}/offers
   -> issuance_records row + offer_trust_id -> candidate invited by email/ID
Candidate login -> POST /offers/structured with matching fields
   -> offer row -> ingestion/evidence jobs -> issuance comparison
   -> decision engine -> VERIFIED -> Verification Passport
```

**Non-Enrolled Company path**

```text
Candidate login -> POST /offers/structured (or /offers/ingest)
   -> GOVAPI snapshot Evidence + DNS/RDAP/crt.sh Evidence + document Evidence
   -> company-contact Consent approval -> POST /offers/{id}/verification-request
   -> PENDING_VERIFICATION -> HR response endpoint or expiry job
   -> VERIFIED / PARTIALLY_VERIFIED / PENDING_VERIFICATION / UNVERIFIABLE
```

### 2.5 Processing model

Upload and verification work never hold an HTTP request open. A mutating endpoint creates a `processing_jobs` row in `QUEUED`, schedules work with FastAPI `BackgroundTasks`, and returns `202 Accepted` with the job ID and current Offer state. The worker moves the job to `PROCESSING`, writes Evidence and checks, invokes the decision engine, then moves the job to `COMPLETED` or `FAILED`. A failed job records a machine-readable error and leaves Authenticity Status unchanged. Structured entry is synchronous for field validation but asynchronous for evidence collection and decision.

---

## 3. Backend stack decision

### 3.1 Recommendation

Use **Python 3.11+** with the following first-build stack:

| Component | Choice | Purpose |
| --- | --- | --- |
| Web framework | FastAPI | REST routing, dependency injection for auth and tenant checks, automatic OpenAPI contract |
| Validation | Pydantic v2 | Strict request/response schemas, Decimal/int money handling, enum validation |
| ORM | SQLAlchemy 2 | Typed data access, transaction boundaries, tenant predicates in repositories |
| Migrations | Alembic | Versioned SQLite schema changes |
| Database | SQLite | Single local file, zero-service setup, adequate for the demo workload |
| HTTP client | httpx | Timeouts, retries, mocked transports in tests |
| Configuration | python-dotenv | Load `.env` into typed settings at startup |
| Identity | Supabase Python/HTTP client | Hosted auth, password storage and user identity |
| Documents | PyMuPDF | Page count, metadata and file inspection for uploaded files only; no OCR and no PDF-to-text pipeline |
| Tests | pytest | Unit, API, integration and fixture-driven decision tests |
| Background work | FastAPI BackgroundTasks plus an in-process job queue backed by `processing_jobs` | Ingestion and evidence jobs for one local process |

### 3.2 Justification

- Verification is rule-heavy: exact and normalised field matching, compensation arithmetic, date consistency, evidence authority ranking, consent gating and reviewer transitions. Expressing those rules in Python keeps the domain layer readable and testable.
- Pydantic v2 gives one strict schema definition for API input, extracted-field mapping and external-integration responses. The LLM prompt uses the same schema version.
- Adaption Labs provides a Python SDK for ADAPI. Choosing Python avoids a second language or a hand-written wrapper for the ingestion provider.
- GOVAPI, crt.sh, DNS-over-HTTPS, RDAP and OpenCode are simple REST integrations; httpx covers them without additional service dependencies.
- FastAPI, SQLite, local file storage and BackgroundTasks produce a complete local build without a container orchestrator, message broker or managed database.
- PyMuPDF reads metadata and page count for Evidence. It does not extract document text; ADAPI owns document ingestion and OpenCode maps ADAPI output to Offer fields.

### 3.3 Alternatives rejected

| Alternative | Decision | Reason |
| --- | --- | --- |
| Node.js + NestJS | Rejected | Introduces a second language alongside the Adaption Python SDK and the Python-first evidence rules without a domain benefit. |
| Django | Rejected | Its ORM, admin, middleware and project layout add structure the local vertical slice does not need; FastAPI plus Pydantic expresses the API contract more directly. |
| Flask | Rejected | Too little built-in structure for typed schemas, dependency-injected authorization and generated API documentation; those pieces would be rebuilt by hand. |
| Celery + Redis / Inngest | Rejected for first build | A broker and separate workers add operational setup. FastAPI BackgroundTasks with persisted `processing_jobs` covers the two demo paths in one process. Introduction requires a new ADR. |

### 3.4 Background job contract

- `POST` endpoints that trigger ingestion or evidence collection insert a `processing_jobs` row and call `BackgroundTasks.add_task`.
- The in-process runner accepts only job IDs, loads the job from the database, and refuses jobs in a state other than `QUEUED`.
- `attempts` increments on every start; `max_attempts` is `2`. Retry happens only for transient external failures defined per integration.
- On process restart, a startup hook requeues jobs left in `QUEUED` or `PROCESSING` with `attempts < max_attempts`; jobs at the limit become `FAILED`.
- Jobs are idempotent: writing an Evidence row uses a deterministic `source_ref` unique key, and decision recomputation is safe to repeat.
- No Celery, Redis, Inngest or external task service exists in the first build.

---

## 4. Technology stack and rationale

| Area | Choice | Rationale |
| --- | --- | --- |
| Frontend | React + TypeScript + Vite + Tailwind CSS + shadcn/ui | Component discipline, typed API models, fast local dev server, restrained design system from `docs/design/uiux.md` |
| Frontend workflow state | XState v5 | Only upload, verification request, Consent and appeal use machines; ordinary tables and forms stay local React state |
| Backend | Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic | See Section 3 |
| Database | SQLite file `data/offertrust.sqlite3` | Local persistence with no service to run |
| Document store | `data/documents/` outside the web root | Private local files with random keys and authorized downloads |
| Auth | Supabase Auth, signed app JWT in HttpOnly cookie, CSRF token | Supabase owns passwords; app owns roles and session cookie |
| Company identity | GOVAPI company-master snapshot via data.gov.in | Dated public Evidence, not live MCA21 |
| Domain Evidence | crt.sh, DNS-over-HTTPS, RDAP | Supporting Evidence only |
| Document ingestion | ADAPI through the Adaption Labs SDK | No in-house OCR; credit quote shown before extraction |
| Field mapping | OpenCode inference, `beam-free` first, `gpt-5-nano` on 403/429 | Strict JSON mapping and anomaly explanation; model recorded in Evidence |
| Verification | Deterministic rules plus authorized human review | Prevents false verification from public data or model output |
| Testing | pytest, httpx MockTransport, Playwright for two demo paths | Covers rules, integrations, API authorization and the UI acceptance criteria |

---

## 5. Repository and folder structure

```text
offertrust/
├── Readme.md
├── GLOSSARY.md
├── docs/
│   ├── design/                 # existing approved design pack plus SRD.md
│   └── adr/                    # existing approved ADRs
├── prototype/
│   └── offertrust-uiux.html    # in-memory clickable UI reference
├── .env.example                # names only; no secret values
├── docker-compose.yml          # optional local convenience; no broker
├── backend/
│   ├── pyproject.toml
│   ├── alembic.ini
│   ├── migrations/
│   │   ├── env.py
│   │   └── versions/
│   │       ├── 0001_identity_and_companies.py
│   │       ├── 0002_offers_and_documents.py
│   │       ├── 0003_evidence_and_requests.py
│   │       ├── 0004_consent_and_fraud.py
│   │       └── 0005_audit_jobs_cache.py
│   ├── app/
│   │   ├── main.py
│   │   ├── core/
│   │   │   ├── config.py
│   │   │   ├── security.py
│   │   │   ├── permissions.py
│   │   │   ├── logging.py
│   │   │   ├── errors.py
│   │   │   └── ids.py
│   │   ├── api/v1/
│   │   │   ├── auth.py
│   │   │   ├── companies.py
│   │   │   ├── offers.py
│   │   │   ├── evidence.py
│   │   │   ├── consent.py
│   │   │   ├── verification.py
│   │   │   ├── fraud.py
│   │   │   ├── reviews.py
│   │   │   ├── admin.py
│   │   │   └── health.py
│   │   ├── schemas/
│   │   │   ├── auth.py
│   │   │   ├── company.py
│   │   │   ├── offer.py
│   │   │   ├── evidence.py
│   │   │   ├── consent.py
│   │   │   ├── verification.py
│   │   │   ├── fraud.py
│   │   │   └── common.py
│   │   ├── models/
│   │   │   ├── base.py
│   │   │   ├── identity.py
│   │   │   ├── offer.py
│   │   │   ├── evidence.py
│   │   │   ├── consent.py
│   │   │   ├── fraud.py
│   │   │   └── infrastructure.py
│   │   ├── repositories/
│   │   │   ├── users.py
│   │   │   ├── companies.py
│   │   │   ├── offers.py
│   │   │   ├── evidence.py
│   │   │   ├── consent.py
│   │   │   ├── fraud.py
│   │   │   └── audit.py
│   │   ├── services/
│   │   │   ├── auth_service.py
│   │   │   ├── company_service.py
│   │   │   ├── offer_service.py
│   │   │   ├── ingestion_service.py
│   │   │   ├── evidence_service.py
│   │   │   ├── decision_service.py
│   │   │   ├── consent_service.py
│   │   │   ├── fraud_service.py
│   │   │   ├── passport_service.py
│   │   │   └── audit_service.py
│   │   ├── integrations/
│   │   │   ├── base.py
│   │   │   ├── govapi.py
│   │   │   ├── adapi.py
│   │   │   ├── opencode.py
│   │   │   ├── crtsh.py
│   │   │   ├── dns.py
│   │   │   └── rdap.py
│   │   ├── rules/
│   │   │   ├── field_matching.py
│   │   │   ├── compensation_rules.py
│   │   │   ├── date_rules.py
│   │   │   ├── duplicate_rules.py
│   │   │   └── decision_rules.py
│   │   ├── workers/
│   │   │   ├── runner.py
│   │   │   ├── ingestion_jobs.py
│   │   │   └── evidence_jobs.py
│   │   └── storage/
│   │       └── local_store.py
│   └── tests/
│       ├── conftest.py
│       ├── fixtures/
│       │   ├── users.json
│       │   ├── companies.json
│       │   ├── offers.json
│       │   ├── govapi.json
│       │   ├── adapi.json
│       │   ├── opencode.json
│       │   └── domain.json
│       ├── unit/
│       ├── api/
│       ├── integration/
│       └── e2e/
└── frontend/
    ├── package.json
    ├── vite.config.ts
    ├── tsconfig.json
    ├── tailwind.config.ts
    ├── index.html
    ├── src/
    │   ├── main.tsx
    │   ├── App.tsx
    │   ├── api/
    │   │   ├── client.ts
    │   │   └── types.ts
    │   ├── components/
    │   │   ├── ui/              # shadcn/ui primitives
    │   │   ├── layout/
    │   │   ├── offers/
    │   │   ├── evidence/
    │   │   ├── consent/
    │   │   └── common/
    │   ├── machines/
    │   │   ├── upload.machine.ts
    │   │   ├── verificationRequest.machine.ts
    │   │   ├── consent.machine.ts
    │   │   └── appeal.machine.ts
    │   ├── routes/
    │   │   ├── login.tsx
    │   │   ├── candidate/
    │   │   ├── hr/
    │   │   └── reviewer/
    │   ├── styles/
    │   └── test/
    └── tests/
        ├── accessibility.spec.ts
        └── demo-paths.spec.ts
```

`docs/`, `prototype/` and `data/` are excluded from application packaging as defined by `.gitignore`. No existing file in this repository is modified by this SRD.

---

## 6. Runtime, configuration and environment contract

### 6.1 Settings loading

`backend/app/core/config.py` defines one immutable `Settings` object loaded from the process environment with `python-dotenv`. Startup fails with a clear message naming every missing required variable. Settings values are never returned by any API, including `/api/v1/admin/config`.

### 6.2 Required environment variables

| Variable | Required | Default | Used by | Purpose |
| --- | --- | --- | --- | --- |
| `GOVAPI` | Yes | none | `integrations/govapi.py` | data.gov.in API key, sent as `api-key` query parameter |
| `ADAPI` | Yes | none | `integrations/adapi.py` | Adaption Labs key, sent as `Authorization: Bearer <ADAPI>` |
| `OPENCODEAPI` | Yes | none | `integrations/opencode.py` | OpenCode key, sent as `Authorization: Bearer <OPENCODEAPI>` |
| `JWT_SECRET` | Yes | none | `core/security.py` | HMAC signing key for session JWTs and CSRF tokens |
| `DATABASE_URL` | Yes for deployment; No for local fallback | `sqlite:///./data/offertrust.sqlite3` | SQLAlchemy runtime engine | Supabase pooled Postgres URL; `pgbouncer` query parameter is stripped at load time |
| `DOCUMENT_STORE_DIR` | No | `./data/documents` | `storage/local_store.py` | Private document directory |
| `EVIDENCE_STORE_DIR` | No | `./data/evidence` | `storage/local_store.py` | Raw integration responses |
| `SESSION_TTL_MINUTES` | No | `60` | Auth service | JWT `exp` and cookie `Max-Age` |
| `CSRF_TTL_MINUTES` | No | `60` | Auth service | CSRF token lifetime |
| `VERIFICATION_REQUEST_TTL_HOURS` | No | `72` | Verification service | Confirmation request expiry |
| `COMPENSATION_GRANT_TTL_DAYS` | No | `2` | Consent service | Default compensation-sharing expiry |
| `UPLOAD_MAX_BYTES` | No | `10485760` | Ingestion service | Maximum accepted document size |
| `HTTP_CONNECT_TIMEOUT_SECONDS` | No | `3.0` | httpx clients | Connect timeout for all integrations |
| `HTTP_READ_TIMEOUT_SECONDS` | No | `8.0` | httpx clients | Default read timeout; overridden per integration below |
| `OPENCODE_PRIMARY_MODEL` | No | `beam-free` | OpenCode integration | First model attempted |
| `OPENCODE_FALLBACK_MODEL` | No | `gpt-5-nano` | OpenCode integration | Model attempted only on 403 or 429 |
| `RATE_LIMIT_PER_MINUTE` | No | `120` | API middleware | In-process per-IP request limit |
| `LOG_LEVEL` | No | `INFO` | `core/logging.py` | Structured log level |
| `CORS_ORIGINS` | No | `http://localhost:5173` | FastAPI middleware | Allowed browser origins |
| `COOKIE_SECURE` | No | `false` local, `true` deployed | Auth service | Cookie `Secure` flag |
| `ADAPI_BASE_URL` | No | SDK-provided base URL | ADAPI integration | Overrides SDK endpoint root when required by the SDK configuration |
| `RDAP_BOOTSTRAP_URL` | No | `https://data.iana.org/rdap/dns.json` | RDAP integration | IANA bootstrap source |

### 6.3 Cookie and CSRF contract

| Item | Value |
| --- | --- |
| Session cookie name | `ot_session` |
| Cookie flags | `HttpOnly`, `SameSite=Lax`, `Secure` when `COOKIE_SECURE=true`, `Path=/`, `Max-Age=SESSION_TTL_MINUTES*60` |
| JWT claims | `sub` user ID, `role`, `company_id` when HR, `jti`, `iat`, `exp`, `iss=offertrust`, `aud=offertrust-api` |
| CSRF cookie name | `ot_csrf`, readable by JavaScript, `SameSite=Lax`, same `Secure` setting, `Max-Age=CSRF_TTL_MINUTES*60` |
| CSRF header | `X-CSRF-Token`, required on every `POST`, `PATCH`, `PUT` and `DELETE` using cookie auth |
| CSRF validation | Constant-time compare of header with decoded CSRF cookie; token value is HMAC-signed with `JWT_SECRET` and bound to session `jti` |
| Failure | `401 AUTH_UNAUTHORIZED` for missing session; `403 CSRF_FAILED` for missing or invalid CSRF token |

### 6.4 Timeout and retry contract

| Integration | Connect | Read | Retries | Retry conditions | Cache TTL |
| --- | --- | --- | --- | --- | --- |
| GOVAPI | 3s | 8s | 2 | 429, 500, 502, 503, 504 | 24 hours |
| crt.sh | 3s | 10s | 1 | 502, 503, 504, timeout | 7 days |
| DNS-over-HTTPS | 3s | 5s | 1 | 502, 503, 504, timeout | 1 hour |
| RDAP bootstrap | 3s | 8s | 1 | 502, 503, 504, timeout | 30 days |
| RDAP domain | 3s | 8s | 1 | 429, 502, 503, 504 | 24 hours |
| ADAPI quote/upload/extract | 5s | 60s | 1 | 429, 500, 502, 503, 504 | Extraction result by SHA-256: 24 hours |
| OpenCode | 3s | 20s | 0 primary retries; 1 fallback call | Fallback only on primary 403 or 429 | Mapping by input hash + model + schema version: 1 hour |

Retries use exponential backoff of 0.5s and 1.0s with jitter below 0.1s. Any integration failure is recorded as Evidence with result `NOT_AVAILABLE` and a limitation explaining the failure. A failure never creates a fraud verdict and never sets `REJECTED`.

---

## 7. Frontend structure and behavior

### 7.1 Routes and screens

| Route | Role | Purpose | Prototype reference |
| --- | --- | --- | --- |
| `/login` | Public | Candidate registration entry and Candidate/HR/Reviewer login | `loginPage()` |
| `/candidate/offers` | Candidate | Work queue of owned Offers with next action | `candidateDashboard()` |
| `/candidate/offers/new` | Candidate | Structured entry or upload path | `candidateSubmit()` |
| `/candidate/offers/new/review` | Candidate | Submission review before commit | `reviewSubmission()` |
| `/candidate/offers/:id` | Candidate | Verification Passport | `passport()` |
| `/candidate/consents` | Candidate | Consent inbox | `consents()` |
| `/candidate/consents/:id` | Candidate | Field-level Consent decision | `consentDetail()` |
| `/candidate/reports` | Candidate | Fraud report and appeal list | `reports()` |
| `/candidate/audit` | Candidate | Own consequential actions | `auditPage()` |
| `/hr` | HR | Company workspace and incoming verification requests | `hrDashboard()` |
| `/hr/offers/new` | HR | Issue Offer and official issuance record | `hrIssue()` |
| `/hr/offers/:id` | HR | Owned company Offer and Passport | `passport()` |
| `/hr/verification-requests` | HR | Request queue | `hrDashboard()` |
| `/hr/verification-requests/:id` | HR | Field-by-field Company Confirmation | `requestDetail()` |
| `/hr/consents` | HR | Approved compensation-sharing grants | `hrConsent()` |
| `/reviewer/cases` | Reviewer | Review queue | `reviewerQueue()` |
| `/reviewer/cases/:id` | Reviewer | Evidence and decision panel | `reviewerCase()` |
| `/admin/audit` | Admin | Audit Log query | `auditPage()` |

Direct URL access to a role-mismatched route renders `403 FORBIDDEN` content with a link to the user's own workspace. The backend remains the authorization authority; route guards only shape navigation.

### 7.2 Frontend implementation rules

- `src/api/client.ts` wraps fetch with `credentials: "include"`, reads the CSRF cookie, sends `X-CSRF-Token`, and maps the API error envelope to a typed `ApiError`.
- Server state uses React Query with query keys that include role and tenant, for example `["offers", "candidate", userId]` and `["company-offers", companyId]`. No response is cached across logout; logout clears the query cache.
- Machine state uses XState only for the four workflows in Section 7.3. Tables, filters and passive forms use local component state.
- Every data screen implements six states: loading, empty with one primary action, error with retry, partial data with `Not available` labels, pending external check, and unavailable source.
- Compensation fields are rendered only when the API response includes them under an active grant. The UI never reconstructs a hidden value from totals.
- Status badges include the status text and a shape/color; color alone never carries meaning.
- Async updates announce through an `aria-live="polite"` region. Dialogs trap focus and return focus to the trigger.
- Mobile layout stacks rows and places the primary action in a fixed bottom bar; tables become field rows with no horizontal scroll.
- Design tokens match the prototype: warm off-white background `#f7f6f2`, paper `#fffefa`, ink `#171717`, muted `#5f5f5a`, border `#d7d5cd`, accent `#2d3b8f`, verified `#176b45`, pending `#8a5b00`, rejected `#a12b2b`. Radii are 0–8px; borders are 1px; no gradients, emoji, fake charts, AI badges, decorative cards or entrance animation.

### 7.3 XState machines

All four machines are XState v5 `createMachine` definitions with typed `context`, `events` and `guards`. Each machine exposes its current state in a compact status strip and maps failure states to an inline explanation plus one primary recovery action.

#### 7.3.1 Upload machine (`upload.machine.ts`)

**Context**: `file: File | null`, `mimeType: string | null`, `sizeBytes: number`, `sha256: string | null`, `quoteId: string | null`, `quoteCredits: number`, `documentId: string | null`, `jobId: string | null`, `extractedFields: ExtractedField[]`, `confirmedFields: Record<string, string>`, `modelUsed: string | null`, `errorCode: string | null`, `attempts: number`.

| State | On entry | Outgoing events |
| --- | --- | --- |
| `idle` | Show `Enter details` and `Upload document` tabs | `SELECT_FILE`, `SWITCH_TO_STRUCTURED`, `RESET` |
| `validatingFile` | Compute client SHA-256 and check MIME/size | `VALIDATE_OK`, `VALIDATE_FAIL` |
| `quoteReview` | Display ADAPI page count and credit cost | `REQUEST_QUOTE`, `QUOTE_RECEIVED`, `QUOTE_FAILED`, `CANCEL` |
| `uploading` | `POST /api/v1/offers/ingest` with multipart file and CSRF | `UPLOAD_ACCEPTED`, `UPLOAD_FAILED`, `CANCEL` |
| `extracting` | Poll `GET /api/v1/processing-jobs/:id` every 1.5s | `EXTRACT_DONE`, `EXTRACT_FAILED`, `POLL_TIMEOUT` |
| `reviewingFields` | Show every extracted field including missing and low-confidence values | `FIELD_CONFIRMED`, `FIELD_CLEARED`, `SUBMIT`, `SWITCH_TO_STRUCTURED` |
| `submitting` | `POST /api/v1/offers/structured` with reviewed values and `document_id` | `SUBMIT_OK`, `SUBMIT_FAILED` |
| `success` | Navigate to `/candidate/offers/:id` and announce completion | `RESET` |
| `failure` | Show reason and one primary recovery action | `RETRY`, `SWITCH_TO_STRUCTURED`, `RESET` |

**Guards**: `withinSizeLimit` (`sizeBytes <= UPLOAD_MAX_BYTES`), `allowedMime` (PDF, PNG, JPEG from the ADAPI SDK capability list), `documentAnalysisConsentGranted`, `quoteAvailable` (`quoteCredits > 0`), `allRequiredFieldsReviewed` (company legal name, job title, currency, issue date present), `hasJobId`, `isRetryable` (`attempts < 2`), `noApiError`.

**Failure paths**: `VALIDATE_FAIL` -> `failure` with `UPLOAD_INVALID_TYPE` or `UPLOAD_TOO_LARGE`; `QUOTE_FAILED` -> `failure` with `EXTERNAL_UNAVAILABLE` and action `Use structured entry`; `UPLOAD_FAILED` -> `failure` with retry; `EXTRACT_FAILED` and `POLL_TIMEOUT` -> `failure` with `PROCESSING_FAILED` and action `Use structured entry`; missing document-analysis Consent -> `failure` with `CONSENT_REQUIRED`; `SUBMIT_FAILED` -> `failure` with retry. Extracted values are never promoted to submitted values until a field is reviewed.

#### 7.3.2 Verification request machine (`verificationRequest.machine.ts`)

**Context**: `offerId`, `companyId: string | null`, `requestedFields: string[]`, `purpose: string`, `consentId: string | null`, `requestId: string | null`, `expiresAt: string | null`, `responseState: string | null`, `reason: string`, `errorCode: string | null`.

| State | On entry | Outgoing events |
| --- | --- | --- |
| `idle` | Show request prerequisites | `OPEN` |
| `checkingConsent` | `GET /api/v1/offers/:id/consents` | `CONSENT_PRESENT`, `CONSENT_MISSING`, `LOAD_FAILED` |
| `awaitingConsent` | Show exact fields and purpose to Candidate | `CONSENT_APPROVED`, `CONSENT_DENIED`, `CANCEL` |
| `creating` | `POST /api/v1/offers/:id/verification-request` | `CREATE_OK`, `CREATE_FAILED` |
| `awaitingResponse` | Show expiry and `PENDING_VERIFICATION` explanation | `RESPONSE_CONFIRMED`, `RESPONSE_PARTIAL`, `RESPONSE_DENIED`, `RESPONSE_UNABLE`, `EXPIRED` |
| `partiallyConfirmed` | Show confirmed and withheld fields | `CLOSE` |
| `confirmed` | Show `VERIFIED` and link to Passport | `CLOSE` |
| `deniedReview` | Show review-flag notice; status remains pending | `CLOSE` |
| `expired` | Show `UNVERIFIABLE` after configured timeout | `CLOSE` |
| `failure` | Show blocked reason and recovery action | `RETRY`, `CANCEL` |

**Guards**: `hasCompanyContactConsent`, `fieldsSubsetOfConsent`, `companyResolved`, `requestNotExpired`, `denialReasonPresent`, `actorIsRequestingHR`, `canRetry`.

**Failure paths**: missing Consent -> `awaitingConsent` then `failure` with `CONSENT_REQUIRED` if denied; unresolved company -> `failure` with `COMPANY_UNRESOLVED` and no external channel guess; `CREATE_FAILED` -> `failure` with retry; `RESPONSE_DENIED` without reason is rejected by backend and kept in `awaitingResponse`; `EXPIRED` -> `expired` with no automatic rejection. HR answer transitions are driven by the backend response, not by client-side status calculation.

#### 7.3.3 Consent machine (`consent.machine.ts`)

**Context**: `consentId`, `requesterName`, `companyName`, `purpose`, `requestedFields: string[]`, `selectedFields: string[]`, `expiresAt`, `decision: "APPROVED" | "DENIED" | "REVOKED" | null`, `decisionReason: string`, `errorCode: string | null`.

| State | On entry | Outgoing events |
| --- | --- | --- |
| `inboxIdle` | Render Consent rows | `LOAD` |
| `loading` | `GET /api/v1/consents/inbox` | `LOADED`, `LOAD_FAILED` |
| `awaitingDecision` | Show requester, fields, purpose, expiry and checkboxes | `TOGGLE_FIELD`, `APPROVE`, `DENY`, `EXPIRE` |
| `approving` | `POST /api/v1/consents/:id/decision` with `APPROVED` and selected fields | `DECISION_OK`, `DECISION_FAILED` |
| `denying` | `POST /api/v1/consents/:id/decision` with `DENIED` | `DECISION_OK`, `DECISION_FAILED` |
| `approved` | Confirm which fields are now visible and until when | `REVOKE`, `CLOSE` |
| `denied` | Confirm no fields were disclosed | `CLOSE` |
| `revoking` | `POST /api/v1/consents/:id/revoke` | `REVOKE_OK`, `REVOKE_FAILED` |
| `revoked` | State that future disclosure stopped and past disclosure stays in Audit Log | `CLOSE` |
| `failure` | Show reason and retry or inbox action | `RETRY`, `CLOSE` |

**Guards**: `actorIsCandidate`, `notExpired`, `atLeastOneFieldSelected`, `fieldsAreSubsetOfRequest`, `compensationRequiresExplicitSelection`, `canRevoke` (`decision === "APPROVED"` and `expiresAt` in the future), `canRetry`.

**Failure paths**: expired request -> `failure` with `CONSENT_EXPIRED`; selecting no field -> stay in `awaitingDecision` with inline validation; field outside request -> `failure` with `VALIDATION_FAILED`; double approval -> `failure` with `STATE_CONFLICT`; revocation after expiry -> `failure` with `CONSENT_EXPIRED`. Compensation sharing never defaults to selected in the UI.

#### 7.3.4 Appeal machine (`appeal.machine.ts`)

**Context**: `caseId`, `appealId`, `grounds: string`, `evidenceIds: string[]`, `findingText`, `assignedReviewer`, `decision: string | null`, `decisionReason: string`, `errorCode: string | null`.

| State | On entry | Outgoing events |
| --- | --- | --- |
| `draft` | Show finding and required grounds field | `ADD_GROUNDS`, `ADD_EVIDENCE`, `REVIEW` |
| `attachingEvidence` | Upload supporting files through authorized endpoint | `EVIDENCE_ADDED`, `EVIDENCE_REJECTED`, `DONE` |
| `reviewing` | Show grounds, evidence list and registry restriction notice | `EDIT`, `SUBMIT`, `CANCEL` |
| `submitting` | `POST /api/v1/fraud-cases/:id/appeal` | `SUBMIT_OK`, `SUBMIT_FAILED` |
| `submitted` | Show receipt and reassignment expectation | `CLOSE` |
| `underReassessment` | Read-only case view with decision pending | `REQUEST_INFO`, `PROVIDE_INFO`, `DECISION_UPHELD`, `DECISION_OVERTURNED` |
| `decidedUpheld` | Show recorded reason and registry effect | `CLOSE` |
| `decidedOverturned` | Show recorded reason and registry effect | `CLOSE` |
| `failure` | Show reason and one recovery action | `RETRY`, `EDIT`, `CLOSE` |

**Guards**: `caseIsSubstantiated`, `noExistingAppeal`, `groundsMinLength` (20 characters), `evidenceWithinLimit` (at most 5 files), `actorIsAffectedParty`, `actorIsAssignedReviewer`, `decisionReasonPresent`, `canRetry`.

**Failure paths**: unsubstantiated case -> `failure` with `STATE_CONFLICT`; duplicate appeal -> `failure` with `CONFLICT`; short grounds -> inline validation; oversized evidence -> `failure` with `UPLOAD_TOO_LARGE`; `SUBMIT_FAILED` -> `failure` with retry; reviewer decision without reason is rejected by backend. Appeal decisions never auto-remove a registry entry; they write a new decision record.

---

## 8. Backend layers

### 8.1 API layer (`app/api/v1`)

- FastAPI routers define paths, status codes, response models and OpenAPI tags.
- Dependencies enforce authentication (`current_user`), CSRF on mutations, active-user checks, and tenant scope (`candidate_scope`, `company_scope`, `case_scope`).
- Routers contain no business rules. They call one service method and map domain errors through the global exception handler.
- All list endpoints accept `limit` (1–100, default 20) and `offset` (default 0) and return `{items, total, limit, offset}`.

### 8.2 Schemas (`app/schemas`)

- Pydantic v2 models with `model_config = ConfigDict(extra="forbid", strict=True)` for requests.
- Enums mirror database checks exactly; no string literal outside an enum.
- Money input accepts an integer paise amount or a decimal INR string with at most two decimal places and converts to integer paise in a validator.
- Response models explicitly omit `password_hash`, secrets, reviewer notes for Candidates, and compensation fields not covered by a grant. The same `OfferResponse` model is used with role-specific serializers.

### 8.3 Services (`app/services`)

- Services own transactions. Each public service method opens one SQLAlchemy session, performs repository calls, writes Audit Log rows for consequential actions, and commits once.
- `offer_service` creates `offer_trust_id` from `id_counters` inside the same transaction as the Offer insert.
- `ingestion_service` validates Consent, computes SHA-256, writes the private file, creates `offer_documents`, obtains the ADAPI quote, and enqueues the extraction job.
- `evidence_service` calls integrations through their typed adapters, caches responses, and writes `verification_checks` plus `verification_evidence`.
- `decision_service` recomputes Authenticity Status from persisted checks and Evidence and is the only writer of that column.
- `consent_service` enforces purpose, field subset, expiry, and one active grant per requester/Offer/purpose pair.
- `fraud_service` enforces report-to-case transition, reviewer assignment, reason requirements and appeal rules.
- `passport_service` projects Offer fields, checks and Evidence into the field-level Passport response including limitations.
- `audit_service` appends immutable rows; no update or delete method exists.

### 8.4 Repositories (`app/repositories`)

- Every Offer query takes an explicit `candidate_user_id` or `company_id` scope and includes it in the SQL `WHERE` clause. There is no unscoped `get_offer`.
- Evidence and check queries take `offer_id` and optional `check_code`.
- Registry queries take `case_id` and reviewer assignment; no public registry query exists.
- Repositories return SQLAlchemy models to services only; API layers receive Pydantic models.

### 8.5 Integrations (`app/integrations`)

- One adapter per external source with a common `IntegrationResult` value: `source`, `status` (`OK`, `EMPTY`, `UNAVAILABLE`, `ERROR`), `payload`, `retrieved_at`, `snapshot_at`, `limitation`, `raw_ref`.
- Adapters own timeout, retry, cache and response-size limits. They never write directly to the database; the Evidence service converts `IntegrationResult` into persisted rows.
- An adapter raises a typed `ExternalUnavailable` only after its retry policy is exhausted.

### 8.6 Rules (`app/rules`)

- `field_matching.py` normalises and compares identity, role and candidate fields. CIN comparison is exact after uppercase and whitespace removal; legal-name comparison uses lowercased punctuation-stripped equality; role comparison uses lowercased whitespace-normalised equality.
- `compensation_rules.py` checks that `ctc_paise == fixed_paise + variable_paise + joining_bonus_paise + other_components_paise` when all components are present, and flags negative or zero amounts.
- `date_rules.py` checks issue date <= acceptance deadline, issue date <= joining date, and flags an expiry date before the current date as lifecycle `EXPIRED` without affecting authenticity.
- `duplicate_rules.py` checks exact SHA-256 equality and identical required-field sets across Candidates; both produce Review Flags only.
- `decision_rules.py` implements Section 12 ordering and returns `(authenticity_status, reason_code, explanation)`.

### 8.7 Workers (`app/workers`)

- `runner.py` loads a `QUEUED` job, marks `PROCESSING`, dispatches by `job_type` (`INGEST_EXTRACT`, `COLLECT_EVIDENCE`, `EXPIRE_REQUEST`), and finalizes the job.
- `ingestion_jobs.py` calls ADAPI, maps returned content with OpenCode, stores extracted fields, then enqueues `COLLECT_EVIDENCE`.
- `evidence_jobs.py` runs GOVAPI, domain and document checks in a fixed order, writes Evidence, then calls the decision engine.
- A job failure writes `error_json` with `code`, `message`, `source`, `action`, `job_id`, `request_id` and `attempt`, and leaves the Offer at its previous Authenticity Status.

---

## 9. Complete API contract

### 9.1 Common contract

- Base path: `/api/v1`. Health endpoints are unversioned.
- Authentication: `ot_session` cookie on every endpoint except `/auth/register/candidate`, `/auth/login`, `/auth/csrf`, `/healthz` and `/readyz`.
- CSRF: required header `X-CSRF-Token` on all mutating methods.
- Success responses are JSON objects; document download is the only binary response.
- List responses: `{ "items": [...], "total": 0, "limit": 20, "offset": 0 }`.
- Error envelope: `{ "error": { "code": "STRING_CODE", "message": "Plain language message", "details": {}, "request_id": "uuid" } }`.
- Money in JSON is an integer paise amount named with the `_paise` suffix. `currency` is `INR` for all offers in this build.
- Offer display IDs use `OT-YYYY-NNNNNN`; request IDs `VR-YYYY-NNNNNN`; Consent IDs `CR-YYYY-NNNNNN`; report IDs `FR-YYYY-NNNNNN`; case IDs `FC-YYYY-NNNNNN`; appeal IDs `AP-YYYY-NNNNNN`.

### 9.2 Error codes

| HTTP | Code | Meaning |
| --- | --- | --- |
| 400 | `VALIDATION_FAILED` | Request body or query does not match schema |
| 400 | `STATE_CONFLICT` | Operation not allowed in current state |
| 401 | `AUTH_UNAUTHORIZED` | Missing, expired or invalid session |
| 401 | `AUTH_INVALID_CREDENTIALS` | Generic login failure for any bad credential |
| 403 | `CSRF_FAILED` | Missing or invalid CSRF token |
| 403 | `AUTH_FORBIDDEN` | Role lacks capability |
| 403 | `TENANT_MISMATCH` | Offer or Company belongs to another tenant |
| 403 | `CONSENT_REQUIRED` | Active Consent grant missing for the requested fields |
| 403 | `CONSENT_DENIED` | Candidate denied the request |
| 403 | `CONSENT_EXPIRED` | Consent grant or request has expired |
| 403 | `REGISTRY_RESTRICTED` | Caller is not assigned to the fraud case |
| 404 | `NOT_FOUND` | Resource does not exist or is not visible to caller |
| 409 | `CONFLICT` | Duplicate resource, duplicate appeal or stale version |
| 413 | `UPLOAD_TOO_LARGE` | File exceeds `UPLOAD_MAX_BYTES` |
| 415 | `UPLOAD_INVALID_TYPE` | MIME type not accepted by ADAPI |
| 422 | `REVIEW_REASON_REQUIRED` | Reviewer or HR denial without a reason |
| 429 | `RATE_LIMITED` | In-process rate limit exceeded |
| 502 | `EXTERNAL_UNAVAILABLE` | Integration failed after its retry policy |
| 502 | `EXTERNAL_QUOTE_REQUIRED` | ADAPI quote not confirmed before extraction |
| 500 | `PROCESSING_FAILED` | Background job failed; Offer status unchanged |

Security rule: `NOT_FOUND` is used instead of `TENANT_MISMATCH` for direct resource IDs when revealing existence would leak another tenant's data. `TENANT_MISMATCH` is used for explicit Company or Offer IDs in a mutation body.

### 9.3 Authentication and identity

#### `GET /api/v1/auth/csrf`
- Auth: none. Sets `ot_csrf`.
- Response `200`: `{ "csrf_token": "signed-token" }`.

#### `POST /api/v1/auth/register/candidate`
- Auth: CSRF only.
- Request:
```json
{ "email": "asha@example.com", "password": "password managed by Supabase Auth", "full_name": "Asha R.", "phone": "+91-9876543210" }
```
- Response `201`: `{ "user_id": "uuid", "email": "asha@example.com", "role": "CANDIDATE", "created_at": "2026-11-29T10:00:00Z" }`; sets session and CSRF cookies.
- Errors: `VALIDATION_FAILED`, `CONFLICT` for duplicate email, `RATE_LIMITED`, `EXTERNAL_UNAVAILABLE` when Supabase Auth cannot complete registration.

#### `POST /api/v1/auth/login`
- Auth: CSRF only.
- Request: `{ "email": "asha@example.com", "password": "..." }`.
- Response `200`: `{ "user_id": "uuid", "email": "...", "role": "CANDIDATE", "company_id": null, "memberships": [], "workspace": "/candidate/offers" }`; rotates session cookie and CSRF token.
- Errors: `AUTH_INVALID_CREDENTIALS` for unknown email, wrong password, inactive user or locked account; `RATE_LIMITED`; `EXTERNAL_UNAVAILABLE` when Supabase Auth cannot complete sign-in. Credential failure text does not distinguish the cause.

#### `POST /api/v1/auth/logout`
- Auth: session and CSRF.
- Request: empty body.
- Response `204`; revokes the `jti` in `session_revocations` and clears cookies.

#### `GET /api/v1/auth/me`
- Auth: session.
- Response `200`: `{ "id": "uuid", "email": "...", "role": "HR", "full_name": "Priya Sharma", "company_id": "uuid", "memberships": [{ "company_id": "uuid", "role": "ISSUER", "is_active": true }], "is_active": true }`.

#### `GET /api/v1/me/profile` and `PATCH /api/v1/me/profile`
- Auth: Candidate session and CSRF for PATCH.
- PATCH request: `{ "full_name": "Asha R.", "phone": "+91-9876543210", "location": "Indore" }`.
- Response `200`: `{ "user_id": "uuid", "full_name": "...", "phone": "...", "location": "...", "email_verified": true }`.

### 9.4 Companies and HR membership

#### `POST /api/v1/companies`
- Auth: Admin or HR with `COMPANY_ADMIN` role intent; CSRF.
- Request:
```json
{ "legal_name": "Acme Technologies Private Limited", "brand_name": "Acme Technologies", "cin": "U72900MP2020PTC123456", "gstin": null, "website": "acmetech.example", "registered_address": "Indore, Madhya Pradesh", "registration_date": "2020-04-11", "state": "Madhya Pradesh", "industry_class": "Software" }
```
- Response `201`: company object with `id`, `enrollment_status: "ENROLLED"`, `snapshot_status`, `created_at`.
- Authorization: creator becomes `COMPANY_ADMIN` in one transaction. Admin may create without membership.

#### `GET /api/v1/companies/{id}`
- Auth: active membership for that Company, Reviewer on an assigned case, or Admin.
- Response `200`: company object including snapshot fields and `snapshot_caveat: "Company snapshot evidence; not live MCA21 and not offer issuance evidence."`.

#### `PATCH /api/v1/companies/{id}`
- Auth: `COMPANY_ADMIN` for that Company or Admin; CSRF.
- Request: any subset of `brand_name`, `gstin`, `website`, `registered_address`, `state`, `industry_class`.
- Response `200`: company object. CIN and legal name changes require an Admin decision and are rejected with `VALIDATION_FAILED` for Company Admin.

#### `POST /api/v1/companies/{id}/members`
- Auth: `COMPANY_ADMIN` for that Company or Admin; CSRF.
- Request: `{ "email": "priya@acmetech.example", "role": "ISSUER" }`. The HR user account must already exist with role `HR`; otherwise `404 NOT_FOUND`.
- Response `201`: `{ "user_id": "uuid", "company_id": "uuid", "role": "ISSUER", "is_active": true, "approved_by_user_id": "uuid" }`.

#### `GET /api/v1/companies/{id}/members`
- Auth: active membership for that Company or Admin.
- Response `200`: list of `{ "user_id", "email", "full_name", "role", "is_active" }`.

#### `PATCH /api/v1/companies/{id}/members/{user_id}`
- Auth: `COMPANY_ADMIN` for that Company or Admin; CSRF.
- Request: `{ "role": "VERIFIER" }` or `{ "is_active": false }`.
- Response `200`: updated membership. Revoking the last active `COMPANY_ADMIN` returns `400 STATE_CONFLICT`.

### 9.5 Offers and documents

#### `POST /api/v1/offers/structured`
- Auth: Candidate session, document-analysis Consent when a `document_id` is supplied, CSRF.
- Request:
```json
{
  "company_legal_name": "Acme Technologies Private Limited",
  "company_id": null,
  "cin": "U72900MP2020PTC123456",
  "website": "acmetech.example",
  "gstin": null,
  "hr_email": "priya@acmetech.example",
  "candidate_full_name": "Asha R.",
  "job_title": "Software Engineer",
  "department": "Engineering",
  "employment_type": "FULL_TIME",
  "work_mode": "HYBRID",
  "currency": "INR",
  "ctc_paise": 120000000,
  "fixed_paise": 100000000,
  "variable_paise": 20000000,
  "joining_bonus_paise": null,
  "other_components_paise": null,
  "issue_date": "2026-11-29",
  "acceptance_deadline": "2026-12-10",
  "joining_date": "2026-12-15",
  "document_id": null,
  "analysis_consent_id": null
}
```
- Response `202`: `{ "offer_id": "uuid", "offer_trust_id": "OT-2026-000001", "authenticity_status": "PENDING_VERIFICATION", "lifecycle_status": "OFFERED", "processing_status": "QUEUED", "job_id": "uuid" }`.
- Behavior: required fields are `company_legal_name`, `candidate_full_name`, `job_title`, `currency`, `issue_date`. Missing fields stay `null` and appear as `Not available` in the Passport.
- Errors: `VALIDATION_FAILED`, `NOT_FOUND` for an unknown `document_id`, `CONSENT_REQUIRED`, `TENANT_MISMATCH` for a `document_id` owned by another Candidate.

#### `POST /api/v1/offers/ingest`
- Auth: Candidate session, active document-analysis Consent, CSRF.
- Request: `multipart/form-data` with `file` (PDF/PNG/JPEG), `analysis_consent_id`, and optional structured fields from the schema above.
- Response `202`:
```json
{ "document_id": "uuid", "quote_id": "quote-id", "quote_credits": 2, "offer_id": null, "job_id": "uuid", "processing_status": "QUEUED" }
```
- Behavior: the endpoint returns the quote cost before extraction proceeds only after the client calls `POST /api/v1/offers/ingest/quote` with file metadata (`mime_type`, `size_bytes`, `page_count` from local inspection). Extraction starts on `POST /api/v1/offers/ingest` with a confirmed quote ID.
- Errors: `UPLOAD_INVALID_TYPE`, `UPLOAD_TOO_LARGE`, `EXTERNAL_QUOTE_REQUIRED`, `EXTERNAL_UNAVAILABLE`, `CONSENT_REQUIRED`.

#### `POST /api/v1/offers/ingest/quote`
- Auth: Candidate session and CSRF.
- Request: `{ "mime_type": "application/pdf", "size_bytes": 248311, "page_count": 1, "analysis_consent_id": "uuid" }`.
- Response `200`: `{ "quote_id": "quote-id", "estimated_pages": 1, "credits": 2, "currency": "ADAPI_CREDITS", "expires_at": "2026-11-29T10:15:00Z" }`. The UI shows this number before extraction.

#### `GET /api/v1/offers`
- Auth: Candidate session.
- Query: `authenticity_status`, `lifecycle_status`, `search` (company or OfferTrust ID), `limit`, `offset`.
- Response `200` items: `{ "offer_id", "offer_trust_id", "company_name", "job_title", "authenticity_status", "lifecycle_status", "processing_status", "submitted_at", "next_action", "review_flag_count" }`. Compensation is not included in list responses.

#### `GET /api/v1/offers/{id}`
- Auth: owning Candidate; HR member of `offers.company_id`; Reviewer assigned to a related case; Admin.
- Response `200`: Offer detail with `fields` and `visible_fields`. Fields not authorized are absent, not null-filled.
```json
{
  "offer_id": "uuid",
  "offer_trust_id": "OT-2026-000001",
  "company_name": "Acme Technologies",
  "job_title": "Software Engineer",
  "authenticity_status": "VERIFIED",
  "lifecycle_status": "OFFERED",
  "processing_status": "COMPLETED",
  "fields": { "company_legal_name": "Acme Technologies Private Limited", "cin": "U72900MP2020PTC123456", "ctc_paise": 120000000 },
  "visible_fields": ["company_legal_name", "cin", "ctc_paise"],
  "compensation_visible": true,
  "compensation_basis": { "consent_id": "uuid", "expires_at": "2026-12-01T10:00:00Z" },
  "review_flags": []
}
```
- HR response excludes compensation unless an active grant exists. Errors: `NOT_FOUND`, `CONSENT_REQUIRED` only for the compensation fields, which are omitted rather than causing a full failure.

#### `GET /api/v1/offers/{id}/verification`
- Auth: same as Offer detail; HR receives only granted fields.
- Response `200` Verification Passport:
```json
{
  "offer_trust_id": "OT-2026-000001",
  "authenticity": { "status": "VERIFIED", "reason_code": "ISSUANCE_RECORD_MATCH", "explanation": "Official issuance record matched required fields." },
  "lifecycle": { "status": "OFFERED" },
  "processing": { "status": "COMPLETED" },
  "verified": [{ "field": "Company identity", "statement": "CIN and legal name matched GOVAPI snapshot", "source": "GOVAPI", "observed_at": "2026-11-29T10:01:00Z" }],
  "not_verified": [{ "field": "GST registration", "statement": "Not checked", "source": "Company confirmation" }],
  "evidence": [{ "field": "ctc_paise", "submitted_value": 120000000, "result": "PASSED", "source": "ISSUANCE_RECORD", "observed_at": "2026-11-29T10:02:00Z", "limitation": "Issuance record from enrolled Company" }],
  "limitations": ["GOVAPI snapshot is dated and is not live MCA21 data.", "Public domain evidence cannot prove offer issuance."]
}
```

#### `GET /api/v1/offers/{id}/evidence`
- Auth: same as Passport.
- Response `200`: `{ "items": [{ "id", "field", "source_type", "source_ref", "retrieved_at", "snapshot_at", "result", "summary", "limitation", "model_name" }], "total", "limit", "offset" }`.

#### `GET /api/v1/offers/{id}/documents/{document_id}/download`
- Auth: owning Candidate, HR member of the Offer's Company with an active grant, Reviewer on assigned case, or Admin.
- Response `200`: binary with `Content-Type` from stored MIME type and `Cache-Control: no-store`.
- Errors: `NOT_FOUND`, `CONSENT_REQUIRED` when an active document grant is missing.

#### `POST /api/v1/offers/{id}/lifecycle`
- Auth: Candidate for `ACCEPTED`, `DECLINED`, `JOINED`; HR member of issuing Company for `WITHDRAWN`; expiry job for `EXPIRED`.
- Request: `{ "lifecycle_status": "ACCEPTED", "reason": "Candidate accepted the offer." }`.
- Response `200`: `{ "offer_trust_id": "OT-2026-000001", "lifecycle_status": "ACCEPTED", "authenticity_status": "VERIFIED", "changed_at": "..." }`. Authenticity Status never changes here.
- Allowed transitions: `OFFERED -> ACCEPTED|DECLINED|WITHDRAWN|EXPIRED`; `ACCEPTED -> JOINED|WITHDRAWN|EXPIRED`; any state -> `EXPIRED` when the acceptance deadline passes. `DECLINED` and `WITHDRAWN` are terminal.

#### `GET /api/v1/processing-jobs/{id}`
- Auth: caller must own the related Offer or Company.
- Response `200`: `{ "job_id", "job_type", "state", "attempts", "max_attempts", "offer_id", "error": { "code", "message", "source", "action", "job_id", "request_id", "attempt" } | null, "created_at", "finished_at" | null }`.

### 9.6 HR issuance and confirmation

#### `POST /api/v1/companies/{id}/offers`
- Auth: `COMPANY_ADMIN` or `ISSUER` active member of Company; CSRF.
- Request: `{ "candidate_email": "asha@example.com", "job_title": "Software Engineer", "department": "Engineering", "currency": "INR", "ctc_paise": 120000000, "fixed_paise": 100000000, "variable_paise": 20000000, "joining_bonus_paise": null, "other_components_paise": null, "issue_date": "2026-11-29", "acceptance_deadline": "2026-12-10", "joining_date": "2026-12-15", "issuer_name": "Priya Sharma" }`.
- Response `201`: `{ "offer_id", "offer_trust_id", "issuance_record_id", "version_no": 1, "issued_at" }`. The Offer starts with Authenticity `PENDING_VERIFICATION`, Lifecycle `OFFERED`, Processing `COMPLETED` until a Candidate submission matches it.
- Errors: `VALIDATION_FAILED`, `NOT_FOUND` for unknown Candidate email, `TENANT_MISMATCH`, `CONFLICT` for duplicate active issuance of the same OfferTrust ID.

#### `GET /api/v1/companies/{id}/offers`
- Auth: active member of Company.
- Query: `authenticity_status`, `lifecycle_status`, `limit`, `offset`.
- Response `200`: issued Offer rows with candidate name, role, statuses and issued date. Compensation appears only with an active grant.

#### `POST /api/v1/companies/{id}/offers/{offer_id}/versions`
- Auth: `COMPANY_ADMIN` or `ISSUER` active member; CSRF.
- Request: `{ "fields": { "ctc_paise": 125000000 }, "reason": "Revised compensation after approval." }`.
- Response `201`: `{ "issuance_record_id", "version_no": 2, "issued_at" }`. Previous versions stay readable in the Passport history.

#### `GET /api/v1/verification-requests`
- Auth: HR member of the recipient Company; scoped to `company_id` from membership.
- Query: `state`, `limit`, `offset`.
- Response `200`: `{ "items": [{ "id", "offer_trust_id", "candidate_name", "job_title", "requested_fields", "expires_at", "state" }], ... }`. Compensation fields appear only under a grant.

#### `GET /api/v1/verification-requests/{id}`
- Auth: HR member of the recipient Company, Candidate owner, Reviewer on assigned case, or Admin.
- Response `200`: full request with `purpose`, `requested_fields`, `confirmed_fields`, `response_reason`, `responded_at` and `expires_at`.

#### `POST /api/v1/verification-requests/{id}/respond`
- Auth: HR member of the recipient Company with role `ISSUER` or `VERIFIER`; CSRF.
- Request:
```json
{
  "outcome": "PARTIALLY_CONFIRMED",
  "confirmed_fields": ["candidate_full_name", "job_title", "issue_date"],
  "reason": "CTC withheld; candidate consent not available to this responder."
}
```
- Outcome rules: `CONFIRMED` requires every requested field in `confirmed_fields`; `PARTIALLY_CONFIRMED` requires at least one; `DENIED` requires a reason of at least 20 characters and creates a Review Flag; `UNABLE_TO_VERIFY` requires a reason and leaves Authenticity Status unchanged.
- Response `200`: `{ "request_id", "state", "confirmed_fields", "offer_trust_id", "authenticity_status", "review_flag_id": null }`.
- Errors: `VALIDATION_FAILED`, `REVIEW_REASON_REQUIRED`, `STATE_CONFLICT` for expired or answered requests, `TENANT_MISMATCH`.

#### `POST /api/v1/offers/{id}/verification-request`
- Auth: owning Candidate with active company-contact Consent; CSRF.
- Request: `{ "consent_id": "uuid", "company_id": "uuid" | null, "recipient_email": "hr@northstar.example", "requested_fields": ["candidate_full_name", "job_title", "issue_date", "ctc_paise"], "purpose": "Confirm offer terms" }`.
- Response `202`: `{ "request_id": "VR-2026-101", "state": "AWAITING_RESPONSE", "expires_at": "...", "offer_trust_id": "OT-2026-000002" }`.
- Behavior: the recipient channel comes from the authenticated company profile or the email supplied by the Candidate and recorded as Candidate-provided. The system does not guess an unverified address.

### 9.7 Consent and disclosure

#### `POST /api/v1/consent-requests`
- Auth: HR session with active Company membership; CSRF.
- Request: `{ "offer_trust_id": "OT-2026-000001", "purpose": "COMPENSATION_SHARING", "requested_fields": ["company_legal_name", "ctc_paise"], "expires_at": "2026-12-01T10:00:00Z" }`.
- Response `201`: `{ "consent_id": "CR-2026-22", "state": "REQUESTED", "expires_at": "..." }`. Only offer existence and the requested field list are visible to HR before approval.

#### `GET /api/v1/consents/inbox`
- Auth: Candidate session.
- Response `200` rows: `{ "consent_id", "requester_name", "company_name", "purpose", "requested_fields", "expires_at", "state" }`.

#### `GET /api/v1/consents/{id}`
- Auth: owning Candidate, requesting HR user, Reviewer on assigned case, or Admin.
- Response `200`: full Consent record including `approved_fields` only when the caller is the Candidate or the requesting HR user.

#### `POST /api/v1/consents/{id}/decision`
- Auth: owning Candidate; CSRF.
- Request: `{ "decision": "APPROVED", "approved_fields": ["company_legal_name", "ctc_paise"], "reason": null }`.
- Response `200`: `{ "consent_id", "state": "APPROVED", "approved_fields", "expires_at", "grant_id": "uuid" }`.
- Errors: `VALIDATION_FAILED` when `approved_fields` is empty or not a subset, `CONSENT_EXPIRED`, `STATE_CONFLICT` for a decided request.

#### `POST /api/v1/consents/{id}/revoke`
- Auth: owning Candidate; CSRF.
- Request: `{ "reason": "Sharing is no longer needed." }`.
- Response `200`: `{ "consent_id", "state": "REVOKED", "revoked_at": "...", "future_disclosure_stopped": true }`. Past disclosure entries stay in the Audit Log.

#### `GET /api/v1/companies/{id}/consent-grants`
- Auth: HR member of Company.
- Response `200`: active grants for that Company's HR users with `{ "grant_id", "candidate_name", "fields", "purpose", "expires_at" }`.

### 9.8 Fraud, review and registry

#### `POST /api/v1/fraud-reports`
- Auth: Candidate or HR member with a visible Offer; CSRF.
- Request: `{ "offer_id": "uuid" | null, "subject_type": "COMPANY", "subject_id": "uuid" | null, "allegation": "Offer letter states a CTC that the company denies issuing.", "evidence_ids": ["evidence-uuid"] }`.
- Response `201`: `{ "report_id": "FR-2026-101", "state": "REPORTED", "created_at": "..." }`.
- Behavior: a report is an allegation. It never changes Authenticity Status, Review Flag state, or registry membership.

#### `POST /api/v1/offers/{id}/fraud-report`
- Auth and request: same as `POST /api/v1/fraud-reports` with `offer_id` supplied by the path.
- Response `201`: same shape. This alias exists for the Candidate Passport action.

#### `GET /api/v1/fraud-reports/mine`
- Auth: Candidate or HR session.
- Response `200`: reports filed by the caller with state and created time.

#### `GET /api/v1/reviews`
- Auth: Reviewer or Admin.
- Query: `state`, `reason_code`, `limit`, `offset`.
- Response `200`: Review Flag rows with Offer ID, reason, Evidence summary, current statuses and assignee.

#### `POST /api/v1/reviews/{id}/decision`
- Auth: Reviewer; CSRF.
- Request: `{ "decision": "REJECT_OFFER", "reason": "Authenticated issuer denied the CTC and supplied a matching issuance record." }`.
- Decision values: `CLEAR_REVIEW_FLAG`, `REJECT_OFFER`, `ESCALATE_TO_FRAUD_CASE`.
- Response `200`: `{ "review_flag_id", "decision", "authenticity_status", "fraud_case_id": null, "recorded_at" }`. `REJECT_OFFER` is the only path that sets `REJECTED`, and only a Reviewer can invoke it.

#### `GET /api/v1/fraud-cases`
- Auth: Reviewer or Admin; Admin sees all cases, Reviewer sees assigned cases plus unassigned queue.
- Response `200`: case rows with state, subject, finding and appeal state.

#### `GET /api/v1/fraud-cases/{id}`
- Auth: assigned Reviewer or Admin.
- Response `200`: case detail with Evidence IDs, finding, reason, decision history and appeals. No Candidate or HR endpoint returns this shape.

#### `POST /api/v1/fraud-cases/{id}/appeal`
- Auth: Candidate or HR user who is the affected party of a `SUBSTANTIATED` case; CSRF.
- Request: `{ "grounds": "The issuance record supplied by the reviewer belongs to a different financial year and is attached here.", "evidence_ids": ["evidence-uuid"] }`.
- Response `201`: `{ "appeal_id", "case_id", "state": "SUBMITTED", "submitted_at" }`.
- Errors: `STATE_CONFLICT` for an unsubstantiated case, `CONFLICT` for an existing appeal, `VALIDATION_FAILED` for grounds shorter than 20 characters, `UPLOAD_TOO_LARGE` for more than 5 files.

#### `POST /api/v1/fraud-cases/{id}/decision`
- Auth: assigned Reviewer or Admin; CSRF.
- Request: `{ "decision": "UPHELD", "reason": "New evidence confirms the original finding." }`.
- Decision values: `SUBSTANTIATED`, `NOT_SUBSTANTIATED`, `DISMISSED`, `UPHELD`, `OVERTURNED`.
- Response `200`: `{ "case_id", "state", "registry_visible": true | false, "decided_by_user_id", "reason", "decided_at" }`. A finding without a reason returns `422 REVIEW_REASON_REQUIRED`.

### 9.9 Administration and health

#### `GET /api/v1/admin/users`
- Auth: Admin. Response `200`: `{ "items": [{ "id", "email", "role", "company_id", "is_active" }], ... }`.

#### `POST /api/v1/admin/users`
- Auth: Admin; CSRF.
- Request: `{ "email", "password", "full_name", "role": "HR" | "REVIEWER" | "ADMIN", "company_id": null | "uuid" }`. Candidate accounts use self-registration.
- Response `201`: `{ "user_id", "email", "role", "company_id", "created_at" }`.

#### `PATCH /api/v1/admin/users/{id}`
- Auth: Admin; CSRF. Request: `{ "is_active": false }`. Response `200`: `{ "user_id", "is_active" }`.

#### `GET /api/v1/admin/audit-logs`
- Auth: Admin or Reviewer on assigned cases.
- Query: `actor_user_id`, `action`, `subject_type`, `subject_id`, `from`, `to`, `limit`, `offset`.
- Response `200` rows: `{ "id", "actor", "action", "subject_type", "subject_id", "reason", "occurred_at", "request_id" }`.

#### `GET /api/v1/admin/config`
- Auth: Admin. Response `200`: non-secret values only: `{ "session_ttl_minutes", "verification_request_ttl_hours", "compensation_grant_ttl_days", "upload_max_bytes", "http_timeouts", "primary_model", "fallback_model", "govapi_snapshot_dataset_id" }`. No API key, secret, database URL or file path is returned.

#### `GET /healthz` and `GET /readyz`
- Auth: none. Responses `200`: `{ "status": "ok" }` and `{ "status": "ready", "database": "ok", "document_store": "ok" }`. `readyz` checks database connectivity and document directory permissions only; it makes no external calls.

---

## 10. Database decision and schema

### 10.1 Database decision

**Decision:** use **Supabase Postgres** as the deployment system of record and **SQLite 3** as the local fallback. Keep all data access behind SQLAlchemy 2 repositories and all schema changes in Alembic migrations. The schema below is compatible with both engines.

**Why SQLite**

- Zero-server setup: one file at `data/offertrust.sqlite3` with no credentials, port or daemon to configure.
- Fully transactional for the two demo paths: one process writes Offers, Evidence, Consents, cases and Audit Log rows; Alembic upgrades and test databases are simple to reset and seed.
- Easy to inspect and reset during the hackathon; `rm data/offertrust.sqlite3*` followed by `alembic upgrade head` and `python -m app.core.seed` gives a clean workspace.
- Sufficient for the expected local load: one Candidate work queue, one HR workspace, hundreds of Evidence rows and two replayable demo flows.

**Pragmas applied on every connection**

```text
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA busy_timeout = 5000;
```

WAL lets readers continue while the single writer commits. The `-wal` and `-shm` sidecar files stay in `data/` and are included in workspace backups. Foreign key enforcement is not optional; it is part of the connection factory, not a migration note.

**Portability rules for a future PostgreSQL move**

- Use SQLAlchemy 2 ORM and Alembic only; no hand-written dialect-specific SQL in application code.
- Store UUIDs as `TEXT`, booleans as `INTEGER` with `CHECK in (0,1)`, timestamps as UTC ISO-8601 `TEXT`, dates as `TEXT`, and money as `INTEGER` paise.
- Store JSON payloads in `TEXT` columns. Pydantic validates the structure on write and parse on read; the database does not enforce JSON shape.
- Avoid PostgreSQL-only column types and features in the first schema: no `JSONB`, native `UUID`, `ARRAY`, generated columns, server-side full-text indexes or row-level security. Application-level tenant predicates provide isolation now; production row-level security is a PostgreSQL-era decision.
- All `CHECK` constraints and indexes used here have direct PostgreSQL equivalents.

**Comparison with PostgreSQL**

| Aspect | SQLite 3 (chosen) | PostgreSQL |
| --- | --- | --- |
| Setup | No server, no credentials, one file | Requires a server, database, role and credentials |
| Concurrency | WAL handles one writer with concurrent local readers | Strong high-concurrency writes and connection pooling |
| JSON | `TEXT` plus application validation | `JSONB` with native operators and indexes |
| Search | `LIKE` over small tables | Full-text search and advanced indexes |
| Row-level security | Application predicates only | Native row-level security policies |
| When to choose | First local build and both demo paths | When demo constraints are exceeded, with a new ADR |

**Files are not database rows.** Uploaded Offer Letters and raw integration responses stay in private local directories. The database stores only `storage_key`, `sha256`, MIME type, size, page count and `raw_ref`. This keeps the database small and makes document access subject to one storage module and one authorized download endpoint.

**Full table inventory** (column types are abbreviated; complete definitions, constraints and relationships follow in Sections 10.3–10.8):

| Table | Columns and types | Constraints | Indexes | Relationships |
| --- | --- | --- | --- | --- |
| `users` | `id TEXT`, `email TEXT`, `password_hash TEXT`, `full_name TEXT`, `role TEXT`, `is_active INTEGER`, `email_verified_at TEXT`, `failed_login_count INTEGER`, `locked_until TEXT`, `created_at TEXT`, `updated_at TEXT` | PK `id`; UNIQUE `email` NOCASE; CHECK role and boolean | unique email | has one `candidate_profiles`; has many memberships, offers, consents, audit logs |
| `candidate_profiles` | `id TEXT`, `user_id TEXT`, `full_name TEXT`, `phone TEXT`, `location TEXT`, `created_at TEXT`, `updated_at TEXT` | PK `id`; UNIQUE `user_id`; FK `user_id` | unique user_id | belongs to `users` |
| `companies` | `id TEXT`, `legal_name TEXT`, `brand_name TEXT`, `cin TEXT`, `gstin TEXT`, `website TEXT`, `registered_address TEXT`, `registration_date TEXT`, `company_status TEXT`, `state TEXT`, `industry_class TEXT`, `enrollment_status TEXT`, `snapshot_status TEXT`, `snapshot_dataset_date TEXT`, `snapshot_retrieved_at TEXT`, `created_by_user_id TEXT`, `created_at TEXT`, `updated_at TEXT` | PK `id`; UNIQUE `cin`; CHECK enrollment and snapshot status; FK creator | unique cin | has many memberships, offers, issuance records, requests |
| `company_memberships` | `id TEXT`, `user_id TEXT`, `company_id TEXT`, `role TEXT`, `is_active INTEGER`, `approved_by_user_id TEXT`, `created_at TEXT`, `updated_at TEXT` | PK `id`; UNIQUE (`user_id`,`company_id`); CHECK role and boolean; FKs | unique pair | joins `users` and `companies` |
| `session_revocations` | `jti TEXT`, `user_id TEXT`, `revoked_at TEXT`, `expires_at TEXT` | PK `jti`; FK `user_id` | PK | belongs to `users` |
| `offers` | `id TEXT`, `offer_trust_id TEXT`, `candidate_user_id TEXT`, `company_id TEXT`, `company_legal_name_submitted TEXT`, `candidate_full_name_submitted TEXT`, `job_title TEXT`, `department TEXT`, `employment_type TEXT`, `work_mode TEXT`, `currency TEXT`, five `*_paise INTEGER`, `issue_date TEXT`, `acceptance_deadline TEXT`, `joining_date TEXT`, `submission_source TEXT`, three status columns `TEXT`, `created_at TEXT`, `updated_at TEXT`, `completed_at TEXT` | PK `id`; UNIQUE `offer_trust_id`; CHECK enums and money >= 0; FKs | candidate+created, company+created, statuses, trust ID | belongs to Candidate and optional Company; parent of versions, documents, fields, checks, Evidence, requests, Consents, flags, reports |
| `offer_versions` | `id TEXT`, `offer_id TEXT`, `version_no INTEGER`, `source TEXT`, `payload_json TEXT`, `reason TEXT`, `created_by_user_id TEXT`, `created_at TEXT` | PK `id`; UNIQUE (`offer_id`,`version_no`); CHECK source; FKs | unique pair | belongs to `offers` |
| `offer_documents` | `id TEXT`, `offer_id TEXT`, `uploader_user_id TEXT`, `storage_key TEXT`, `original_filename TEXT`, `mime_type TEXT`, `size_bytes INTEGER`, `sha256 TEXT`, `page_count INTEGER`, `pdf_metadata_json TEXT`, `quote_id TEXT`, `quote_credits INTEGER`, `ingestion_state TEXT`, `created_at TEXT`, `updated_at TEXT` | PK `id`; UNIQUE `storage_key`; CHECK MIME, size, state; FKs | offer, sha256 | belongs to `offers` and uploader; parent of extracted fields |
| `offer_extracted_fields` | `id TEXT`, `offer_id TEXT`, `document_id TEXT`, `field_name TEXT`, `value_text TEXT`, `source_page INTEGER`, `source_text TEXT`, `confidence REAL`, `extraction_method TEXT`, `model_name TEXT`, `mapping_version TEXT`, `created_at TEXT` | PK `id`; CHECK confidence 0–1 and method; FKs | offer+field | belongs to `offers` and `offer_documents` |
| `issuance_records` | `id TEXT`, `offer_id TEXT`, `company_id TEXT`, `issuer_user_id TEXT`, `version_no INTEGER`, `fields_json TEXT`, `issued_at TEXT`, `revoked_at TEXT` | PK `id`; UNIQUE (`offer_id`,`version_no`); FKs | unique pair | belongs to `offers`, `companies`, issuer |
| `id_counters` | `name TEXT`, `next_value INTEGER` | PK `name`; NOT NULL | PK | standalone sequence source for display IDs |
| `verification_checks` | `id TEXT`, `offer_id TEXT`, `check_code TEXT`, `result TEXT`, `expected_json TEXT`, `observed_json TEXT`, `explanation TEXT`, `created_at TEXT` | PK `id`; CHECK result; FK `offer_id` | offer+code | belongs to `offers`; referenced by Evidence |
| `verification_evidence` | `id TEXT`, `offer_id TEXT`, `check_id TEXT`, `source_type TEXT`, `source_ref TEXT`, `field_name TEXT`, `summary TEXT`, `observed_value TEXT`, `limitation TEXT`, `retrieved_at TEXT`, `snapshot_at TEXT`, `raw_ref TEXT`, `model_name TEXT`, `prompt_version TEXT`, `created_at TEXT` | PK `id`; UNIQUE (`offer_id`,`source_type`,`source_ref`,`field_name`); CHECK source type; FKs | offer+source+time | belongs to `offers`, optional check |
| `verification_requests` | `id TEXT`, `request_display_id TEXT`, `offer_id TEXT`, `company_id TEXT`, `created_by_user_id TEXT`, `recipient_email TEXT`, `channel_source TEXT`, `consent_id TEXT`, `requested_fields_json TEXT`, `purpose TEXT`, `state TEXT`, `confirmed_fields_json TEXT`, `response_reason TEXT`, `responded_by_user_id TEXT`, `created_at TEXT`, `expires_at TEXT`, `responded_at TEXT` | PK `id`; UNIQUE display ID; CHECK channel and state; FKs | company+state+expiry, offer | belongs to `offers`, optional Company, creator, responder and Consent |
| `processing_jobs` | `id TEXT`, `offer_id TEXT`, `document_id TEXT`, `job_type TEXT`, `state TEXT`, `attempts INTEGER`, `max_attempts INTEGER`, `payload_json TEXT`, `error_json TEXT`, `created_at TEXT`, `started_at TEXT`, `finished_at TEXT` | PK `id`; CHECK job type and state; FKs | state+created | belongs to optional `offers` and `offer_documents` |
| `external_cache` | `cache_key TEXT`, `source TEXT`, `payload_json TEXT`, `raw_ref TEXT`, `fetched_at TEXT`, `expires_at TEXT`, `metadata_json TEXT` | PK `cache_key`; CHECK source | expiry | standalone cache with private `raw_ref` |
| `consents` | `id TEXT`, `consent_display_id TEXT`, `offer_id TEXT`, `candidate_user_id TEXT`, `requester_user_id TEXT`, `purpose TEXT`, `requested_fields_json TEXT`, `approved_fields_json TEXT`, `state TEXT`, `reason TEXT`, `created_at TEXT`, `decided_at TEXT`, `expires_at TEXT`, `revoked_at TEXT` | PK `id`; UNIQUE display ID; CHECK purpose and state; FKs | candidate+state+expiry, requester+state | belongs to `offers`, Candidate, requester; parent of grants |
| `compensation_sharing_grants` | `id TEXT`, `consent_id TEXT`, `offer_id TEXT`, `grantor_user_id TEXT`, `grantee_user_id TEXT`, `company_id TEXT`, `fields_json TEXT`, `purpose TEXT`, `issued_at TEXT`, `expires_at TEXT`, `revoked_at TEXT` | PK `id`; FKs | grantee+company+offer | belongs to Consent, Offer, grantor, grantee, Company |
| `review_flags` | `id TEXT`, `offer_id TEXT`, `reason_code TEXT`, `detail TEXT`, `source_evidence_id TEXT`, `state TEXT`, `created_by TEXT`, `created_at TEXT`, `cleared_at TEXT` | PK `id`; CHECK state; FKs | offer+state | belongs to `offers`; optional Evidence source |
| `fraud_reports` | `id TEXT`, `report_display_id TEXT`, `offer_id TEXT`, `reporter_user_id TEXT`, `subject_type TEXT`, `subject_id TEXT`, `allegation TEXT`, `evidence_json TEXT`, `state TEXT`, `created_at TEXT`, `updated_at TEXT` | PK `id`; UNIQUE display ID; CHECK subject type, state, allegation length; FKs | state+created | belongs to optional Offer and reporter; has one case |
| `fraud_cases` | `id TEXT`, `case_display_id TEXT`, `report_id TEXT`, `subject_type TEXT`, `subject_id TEXT`, `assigned_reviewer_user_id TEXT`, `state TEXT`, `evidence_json TEXT`, `finding_text TEXT`, `reason_text TEXT`, `decided_by_user_id TEXT`, `decided_at TEXT`, `created_at TEXT`, `updated_at TEXT` | PK `id`; UNIQUE display ID and `report_id`; CHECK state; FKs | reviewer+state | belongs to one `fraud_reports`; has one appeal |
| `appeals` | `id TEXT`, `appeal_display_id TEXT`, `case_id TEXT`, `appellant_user_id TEXT`, `grounds TEXT`, `evidence_json TEXT`, `state TEXT`, `decided_by_user_id TEXT`, `decision_reason TEXT`, `submitted_at TEXT`, `decided_at TEXT` | PK `id`; UNIQUE display ID and `case_id`; CHECK grounds length and state; FKs | unique case | belongs to one `fraud_cases` and appellant |
| `audit_logs` | `id TEXT`, `actor_user_id TEXT`, `actor_type TEXT`, `action TEXT`, `subject_type TEXT`, `subject_id TEXT`, `offer_id TEXT`, `metadata_json TEXT`, `reason TEXT`, `occurred_at TEXT`, `request_id TEXT`, `ip_hash TEXT`, `user_agent_hash TEXT` | PK `id`; CHECK actor type; FKs | occurred desc, subject+ID | belongs to optional actor and Offer |

### 10.2 Storage conventions


- SQLite file: `data/offertrust.sqlite3`; foreign keys enabled with `PRAGMA foreign_keys=ON` on every connection.
- Primary keys are UUIDv4 `TEXT`. Timestamps are `TEXT` UTC ISO-8601. Booleans are `INTEGER` constrained to `0` or `1`. Money is `INTEGER` paise.
- All mutable tables carry `created_at` and `updated_at` unless stated otherwise. All `updated_at` values are set by the service layer, not by database triggers.
- Enum columns are enforced with SQLite `CHECK` constraints and mirrored by Pydantic enums.
- JSON columns are `TEXT` containing a JSON object or array; services validate them against a schema before write.

### 10.3 Identity tables

**`users`**

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | TEXT | PK |
| `email` | TEXT | NOT NULL, UNIQUE, `COLLATE NOCASE` |
| `supabase_auth_user_id` | TEXT | NOT NULL, UNIQUE, Supabase Auth user ID |
| `full_name` | TEXT | NOT NULL |
| `role` | TEXT | NOT NULL, CHECK in `CANDIDATE`,`HR`,`REVIEWER`,`ADMIN` |
| `is_active` | INTEGER | NOT NULL DEFAULT 1, CHECK in 0,1 |
| `email_verified_at` | TEXT | NULL |
| `failed_login_count` | INTEGER | NOT NULL DEFAULT 0 |
| `locked_until` | TEXT | NULL |
| `created_at` | TEXT | NOT NULL |
| `updated_at` | TEXT | NOT NULL |

**`candidate_profiles`**

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | TEXT | PK |
| `user_id` | TEXT | NOT NULL, UNIQUE, FK `users.id` ON DELETE CASCADE |
| `full_name` | TEXT | NOT NULL |
| `phone` | TEXT | NULL |
| `location` | TEXT | NULL |
| `created_at` | TEXT | NOT NULL |
| `updated_at` | TEXT | NOT NULL |

**`companies`**

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | TEXT | PK |
| `legal_name` | TEXT | NOT NULL |
| `brand_name` | TEXT | NULL |
| `cin` | TEXT | NULL, UNIQUE |
| `gstin` | TEXT | NULL |
| `website` | TEXT | NULL |
| `registered_address` | TEXT | NULL |
| `registration_date` | TEXT | NULL |
| `company_status` | TEXT | NULL |
| `state` | TEXT | NULL |
| `industry_class` | TEXT | NULL |
| `enrollment_status` | TEXT | NOT NULL, CHECK in `ENROLLED`,`NON_ENROLLED` |
| `snapshot_status` | TEXT | NOT NULL DEFAULT `NOT_CHECKED`, CHECK in `NOT_CHECKED`,`MATCHED`,`NOT_MATCHED`,`UNAVAILABLE` |
| `snapshot_dataset_date` | TEXT | NULL |
| `snapshot_retrieved_at` | TEXT | NULL |
| `created_by_user_id` | TEXT | NULL, FK `users.id` |
| `created_at` | TEXT | NOT NULL |
| `updated_at` | TEXT | NOT NULL |

**`company_memberships`**

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | TEXT | PK |
| `user_id` | TEXT | NOT NULL, FK `users.id` ON DELETE CASCADE |
| `company_id` | TEXT | NOT NULL, FK `companies.id` ON DELETE CASCADE |
| `role` | TEXT | NOT NULL, CHECK in `COMPANY_ADMIN`,`ISSUER`,`VERIFIER` |
| `is_active` | INTEGER | NOT NULL DEFAULT 1, CHECK in 0,1 |
| `approved_by_user_id` | TEXT | NULL, FK `users.id` |
| `created_at` | TEXT | NOT NULL |
| `updated_at` | TEXT | NOT NULL |
| — | — | UNIQUE (`user_id`, `company_id`) |

**`session_revocations`**

| Column | Type | Constraints |
| --- | --- | --- |
| `jti` | TEXT | PK |
| `user_id` | TEXT | NOT NULL, FK `users.id` ON DELETE CASCADE |
| `revoked_at` | TEXT | NOT NULL |
| `expires_at` | TEXT | NOT NULL |

### 10.4 Offer tables

**`offers`**

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | TEXT | PK |
| `offer_trust_id` | TEXT | NOT NULL, UNIQUE |
| `candidate_user_id` | TEXT | NOT NULL, FK `users.id` |
| `company_id` | TEXT | NULL, FK `companies.id` |
| `company_legal_name_submitted` | TEXT | NOT NULL |
| `candidate_full_name_submitted` | TEXT | NOT NULL |
| `job_title` | TEXT | NOT NULL |
| `department` | TEXT | NULL |
| `employment_type` | TEXT | NULL, CHECK in `FULL_TIME`,`PART_TIME`,`INTERNSHIP`,`CONTRACT` |
| `work_mode` | TEXT | NULL, CHECK in `ON_SITE`,`HYBRID`,`REMOTE` |
| `currency` | TEXT | NOT NULL DEFAULT `INR`, CHECK = `INR` |
| `ctc_paise` | INTEGER | NULL, CHECK >= 0 |
| `fixed_paise` | INTEGER | NULL, CHECK >= 0 |
| `variable_paise` | INTEGER | NULL, CHECK >= 0 |
| `joining_bonus_paise` | INTEGER | NULL, CHECK >= 0 |
| `other_components_paise` | INTEGER | NULL, CHECK >= 0 |
| `issue_date` | TEXT | NOT NULL |
| `acceptance_deadline` | TEXT | NULL |
| `joining_date` | TEXT | NULL |
| `submission_source` | TEXT | NOT NULL, CHECK in `STRUCTURED`,`ADAPI` |
| `authenticity_status` | TEXT | NOT NULL, CHECK in `VERIFIED`,`PARTIALLY_VERIFIED`,`PENDING_VERIFICATION`,`UNVERIFIABLE`,`REJECTED`, DEFAULT `PENDING_VERIFICATION` |
| `lifecycle_status` | TEXT | NOT NULL, CHECK in `OFFERED`,`ACCEPTED`,`DECLINED`,`WITHDRAWN`,`JOINED`,`EXPIRED`, DEFAULT `OFFERED` |
| `processing_status` | TEXT | NOT NULL, CHECK in `QUEUED`,`PROCESSING`,`COMPLETED`,`FAILED`, DEFAULT `QUEUED` |
| `created_at` | TEXT | NOT NULL |
| `updated_at` | TEXT | NOT NULL |
| `completed_at` | TEXT | NULL |

**`offer_versions`**

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | TEXT | PK |
| `offer_id` | TEXT | NOT NULL, FK `offers.id` ON DELETE CASCADE |
| `version_no` | INTEGER | NOT NULL |
| `source` | TEXT | NOT NULL, CHECK in `STRUCTURED`,`ADAPI`,`ISSUANCE`,`EXTRACTION` |
| `payload_json` | TEXT | NOT NULL |
| `reason` | TEXT | NULL |
| `created_by_user_id` | TEXT | NULL, FK `users.id` |
| `created_at` | TEXT | NOT NULL |
| — | — | UNIQUE (`offer_id`, `version_no`) |

**`offer_documents`**

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | TEXT | PK |
| `offer_id` | TEXT | NULL, FK `offers.id` ON DELETE CASCADE |
| `uploader_user_id` | TEXT | NOT NULL, FK `users.id` |
| `storage_key` | TEXT | NOT NULL, UNIQUE |
| `original_filename` | TEXT | NOT NULL |
| `mime_type` | TEXT | NOT NULL, CHECK in `application/pdf`,`image/png`,`image/jpeg` |
| `size_bytes` | INTEGER | NOT NULL, CHECK <= `UPLOAD_MAX_BYTES` |
| `sha256` | TEXT | NOT NULL |
| `page_count` | INTEGER | NOT NULL |
| `pdf_metadata_json` | TEXT | NULL |
| `quote_id` | TEXT | NULL |
| `quote_credits` | INTEGER | NULL |
| `ingestion_state` | TEXT | NOT NULL, CHECK in `UPLOADED`,`QUOTED`,`EXTRACTING`,`COMPLETED`,`FAILED` |
| `created_at` | TEXT | NOT NULL |
| `updated_at` | TEXT | NOT NULL |

**`offer_extracted_fields`**

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | TEXT | PK |
| `offer_id` | TEXT | NOT NULL, FK `offers.id` ON DELETE CASCADE |
| `document_id` | TEXT | NOT NULL, FK `offer_documents.id` ON DELETE CASCADE |
| `field_name` | TEXT | NOT NULL |
| `value_text` | TEXT | NULL |
| `source_page` | INTEGER | NULL |
| `source_text` | TEXT | NULL |
| `confidence` | REAL | NULL, CHECK between 0 and 1 |
| `extraction_method` | TEXT | NOT NULL, CHECK in `ADAPI`,`OPENCODE`,`STRUCTURED` |
| `model_name` | TEXT | NULL |
| `mapping_version` | TEXT | NOT NULL |
| `created_at` | TEXT | NOT NULL |
| — | — | INDEX (`offer_id`, `field_name`) |

**`issuance_records`**

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | TEXT | PK |
| `offer_id` | TEXT | NOT NULL, FK `offers.id` ON DELETE CASCADE |
| `company_id` | TEXT | NOT NULL, FK `companies.id` |
| `issuer_user_id` | TEXT | NOT NULL, FK `users.id` |
| `version_no` | INTEGER | NOT NULL |
| `fields_json` | TEXT | NOT NULL |
| `issued_at` | TEXT | NOT NULL |
| `revoked_at` | TEXT | NULL |
| — | — | UNIQUE (`offer_id`, `version_no`) |

**`id_counters`**

| Column | Type | Constraints |
| --- | --- | --- |
| `name` | TEXT | PK, values `OFFER`,`VERIFICATION_REQUEST`,`CONSENT`,`FRAUD_REPORT`,`FRAUD_CASE`,`APPEAL` |
| `next_value` | INTEGER | NOT NULL DEFAULT 1 |

### 10.5 Evidence and request tables

**`verification_checks`**

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | TEXT | PK |
| `offer_id` | TEXT | NOT NULL, FK `offers.id` ON DELETE CASCADE |
| `check_code` | TEXT | NOT NULL |
| `result` | TEXT | NOT NULL, CHECK in `NOT_CHECKED`,`PASSED`,`FAILED`,`PARTIALLY_MATCHED`,`PENDING_EXTERNAL_CONFIRMATION`,`NOT_AVAILABLE`,`NOT_APPLICABLE` |
| `expected_json` | TEXT | NULL |
| `observed_json` | TEXT | NULL |
| `explanation` | TEXT | NOT NULL |
| `created_at` | TEXT | NOT NULL |
| — | — | INDEX (`offer_id`, `check_code`) |

Check codes: `CIN_MATCH`, `LEGAL_NAME_MATCH`, `COMPANY_STATUS`, `DOMAIN_PRESENT`, `DOMAIN_AGE`, `CERTIFICATE_HISTORY`, `RDAP_PRESENT`, `HR_EMAIL_DOMAIN`, `CANDIDATE_PROFILE_MATCH`, `ROLE_MATCH`, `COMPENSATION_ARITHMETIC`, `COMPENSATION_MATCH`, `OFFER_ID_UNIQUE`, `ISSUANCE_RECORD_MATCH`, `COMPANY_CONFIRMATION`, `DATE_CONSISTENCY`, `DOCUMENT_HASH`, `DOCUMENT_METADATA`, `EXTRACTION_CONSISTENCY`, `LLM_ANOMALY`.

**`verification_evidence`**

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | TEXT | PK |
| `offer_id` | TEXT | NOT NULL, FK `offers.id` ON DELETE CASCADE |
| `check_id` | TEXT | NULL, FK `verification_checks.id` ON DELETE SET NULL |
| `source_type` | TEXT | NOT NULL, CHECK in `GOVAPI`,`CRT_SH`,`DNS`,`RDAP`,`DOCUMENT`,`LLM`,`ISSUANCE_RECORD`,`COMPANY_CONFIRMATION`,`REVIEW_DECISION`,`CANDIDATE_PROFILE` |
| `source_ref` | TEXT | NOT NULL |
| `field_name` | TEXT | NULL |
| `summary` | TEXT | NOT NULL |
| `observed_value` | TEXT | NULL |
| `limitation` | TEXT | NOT NULL |
| `retrieved_at` | TEXT | NOT NULL |
| `snapshot_at` | TEXT | NULL |
| `raw_ref` | TEXT | NULL |
| `model_name` | TEXT | NULL |
| `prompt_version` | TEXT | NULL |
| `created_at` | TEXT | NOT NULL |
| — | — | UNIQUE (`offer_id`, `source_type`, `source_ref`, `field_name`) |

**`verification_requests`**

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | TEXT | PK |
| `request_display_id` | TEXT | NOT NULL, UNIQUE |
| `offer_id` | TEXT | NOT NULL, FK `offers.id` ON DELETE CASCADE |
| `company_id` | TEXT | NULL, FK `companies.id` |
| `created_by_user_id` | TEXT | NOT NULL, FK `users.id` |
| `recipient_email` | TEXT | NOT NULL |
| `channel_source` | TEXT | NOT NULL, CHECK in `COMPANY_PROFILE`,`CANDIDATE_PROVIDED` |
| `consent_id` | TEXT | NULL, FK `consents.id` ON DELETE SET NULL |
| `requested_fields_json` | TEXT | NOT NULL |
| `purpose` | TEXT | NOT NULL |
| `state` | TEXT | NOT NULL, CHECK in `DRAFT`,`AWAITING_RESPONSE`,`CONFIRMED`,`PARTIALLY_CONFIRMED`,`DENIED`,`UNABLE_TO_VERIFY`,`EXPIRED`,`CANCELLED` |
| `confirmed_fields_json` | TEXT | NULL |
| `response_reason` | TEXT | NULL |
| `responded_by_user_id` | TEXT | NULL, FK `users.id` |
| `created_at` | TEXT | NOT NULL |
| `expires_at` | TEXT | NOT NULL |
| `responded_at` | TEXT | NULL |

**`processing_jobs`**

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | TEXT | PK |
| `offer_id` | TEXT | NULL, FK `offers.id` ON DELETE CASCADE |
| `document_id` | TEXT | NULL, FK `offer_documents.id` ON DELETE CASCADE |
| `job_type` | TEXT | NOT NULL, CHECK in `INGEST_EXTRACT`,`COLLECT_EVIDENCE`,`EXPIRE_REQUEST` |
| `state` | TEXT | NOT NULL, CHECK in `QUEUED`,`PROCESSING`,`COMPLETED`,`FAILED` |
| `attempts` | INTEGER | NOT NULL DEFAULT 0 |
| `max_attempts` | INTEGER | NOT NULL DEFAULT 2 |
| `payload_json` | TEXT | NOT NULL |
| `error_json` | TEXT | NULL |
| `created_at` | TEXT | NOT NULL |
| `started_at` | TEXT | NULL |
| `finished_at` | TEXT | NULL |
| — | — | INDEX (`state`, `created_at`) |

**`external_cache`**

| Column | Type | Constraints |
| --- | --- | --- |
| `cache_key` | TEXT | PK |
| `source` | TEXT | NOT NULL, CHECK in `GOVAPI`,`CRT_SH`,`DNS`,`RDAP`,`ADAPI`,`OPENCODE` |
| `payload_json` | TEXT | NOT NULL |
| `raw_ref` | TEXT | NULL |
| `fetched_at` | TEXT | NOT NULL |
| `expires_at` | TEXT | NOT NULL |
| `metadata_json` | TEXT | NULL |

### 10.6 Consent tables

**`consents`**

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | TEXT | PK |
| `consent_display_id` | TEXT | NOT NULL, UNIQUE |
| `offer_id` | TEXT | NOT NULL, FK `offers.id` ON DELETE CASCADE |
| `candidate_user_id` | TEXT | NOT NULL, FK `users.id` |
| `requester_user_id` | TEXT | NOT NULL, FK `users.id` |
| `purpose` | TEXT | NOT NULL, CHECK in `DOCUMENT_ANALYSIS`,`COMPANY_CONTACT`,`COMPENSATION_SHARING` |
| `requested_fields_json` | TEXT | NOT NULL |
| `approved_fields_json` | TEXT | NULL |
| `state` | TEXT | NOT NULL, CHECK in `REQUESTED`,`APPROVED`,`DENIED`,`REVOKED`,`EXPIRED` |
| `reason` | TEXT | NULL |
| `created_at` | TEXT | NOT NULL |
| `decided_at` | TEXT | NULL |
| `expires_at` | TEXT | NOT NULL |
| `revoked_at` | TEXT | NULL |

**`compensation_sharing_grants`**

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | TEXT | PK |
| `consent_id` | TEXT | NOT NULL, FK `consents.id` ON DELETE CASCADE |
| `offer_id` | TEXT | NOT NULL, FK `offers.id` ON DELETE CASCADE |
| `grantor_user_id` | TEXT | NOT NULL, FK `users.id` |
| `grantee_user_id` | TEXT | NOT NULL, FK `users.id` |
| `company_id` | TEXT | NOT NULL, FK `companies.id` |
| `fields_json` | TEXT | NOT NULL |
| `purpose` | TEXT | NOT NULL |
| `issued_at` | TEXT | NOT NULL |
| `expires_at` | TEXT | NOT NULL |
| `revoked_at` | TEXT | NULL |
| — | — | INDEX (`grantee_user_id`, `company_id`, `offer_id`) |

### 10.7 Review, fraud and audit tables

**`review_flags`**

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | TEXT | PK |
| `offer_id` | TEXT | NOT NULL, FK `offers.id` ON DELETE CASCADE |
| `reason_code` | TEXT | NOT NULL |
| `detail` | TEXT | NOT NULL |
| `source_evidence_id` | TEXT | NULL, FK `verification_evidence.id` ON DELETE SET NULL |
| `state` | TEXT | NOT NULL, CHECK in `OPEN`,`CLEARED`,`ESCALATED` DEFAULT `OPEN` |
| `created_by` | TEXT | NULL, FK `users.id` |
| `created_at` | TEXT | NOT NULL |
| `cleared_at` | TEXT | NULL |

Reason codes: `ISSUANCE_FIELD_MISMATCH`, `CANDIDATE_MISMATCH`, `DUPLICATE_OFFER_ID`, `DUPLICATE_DOCUMENT_HASH`, `LLM_ANOMALY`, `AUTHENTICATED_DENIAL`, `EVIDENCE_UNAVAILABLE`.

**`fraud_reports`**

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | TEXT | PK |
| `report_display_id` | TEXT | NOT NULL, UNIQUE |
| `offer_id` | TEXT | NULL, FK `offers.id` ON DELETE SET NULL |
| `reporter_user_id` | TEXT | NOT NULL, FK `users.id` |
| `subject_type` | TEXT | NOT NULL, CHECK in `CANDIDATE`,`HR_USER`,`COMPANY`,`OFFER` |
| `subject_id` | TEXT | NOT NULL |
| `allegation` | TEXT | NOT NULL, CHECK length >= 20 |
| `evidence_json` | TEXT | NOT NULL |
| `state` | TEXT | NOT NULL, CHECK in `REPORTED`,`UNDER_REVIEW`,`SUBSTANTIATED`,`NOT_SUBSTANTIATED`,`DISMISSED`,`APPEALED`,`CLOSED` |
| `created_at` | TEXT | NOT NULL |
| `updated_at` | TEXT | NOT NULL |

**`fraud_cases`**

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | TEXT | PK |
| `case_display_id` | TEXT | NOT NULL, UNIQUE |
| `report_id` | TEXT | NOT NULL, UNIQUE, FK `fraud_reports.id` ON DELETE CASCADE |
| `subject_type` | TEXT | NOT NULL |
| `subject_id` | TEXT | NOT NULL |
| `assigned_reviewer_user_id` | TEXT | NULL, FK `users.id` |
| `state` | TEXT | NOT NULL, CHECK in `UNDER_REVIEW`,`SUBSTANTIATED`,`NOT_SUBSTANTIATED`,`DISMISSED`,`APPEALED`,`CLOSED` |
| `evidence_json` | TEXT | NOT NULL |
| `finding_text` | TEXT | NULL |
| `reason_text` | TEXT | NULL |
| `decided_by_user_id` | TEXT | NULL, FK `users.id` |
| `decided_at` | TEXT | NULL |
| `created_at` | TEXT | NOT NULL |
| `updated_at` | TEXT | NOT NULL |

**`appeals`**

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | TEXT | PK |
| `appeal_display_id` | TEXT | NOT NULL, UNIQUE |
| `case_id` | TEXT | NOT NULL, FK `fraud_cases.id` ON DELETE CASCADE |
| `appellant_user_id` | TEXT | NOT NULL, FK `users.id` |
| `grounds` | TEXT | NOT NULL, CHECK length >= 20 |
| `evidence_json` | TEXT | NOT NULL |
| `state` | TEXT | NOT NULL, CHECK in `SUBMITTED`,`UNDER_REASSESSMENT`,`UPHELD`,`OVERTURNED`,`CLOSED` |
| `decided_by_user_id` | TEXT | NULL, FK `users.id` |
| `decision_reason` | TEXT | NULL |
| `submitted_at` | TEXT | NOT NULL |
| `decided_at` | TEXT | NULL |
| — | — | UNIQUE (`case_id`) |

**`audit_logs`**

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | TEXT | PK |
| `actor_user_id` | TEXT | NULL, FK `users.id` ON DELETE SET NULL |
| `actor_type` | TEXT | NOT NULL, CHECK in `CANDIDATE`,`HR`,`REVIEWER`,`ADMIN`,`SYSTEM`,`DECISION_ENGINE` |
| `action` | TEXT | NOT NULL |
| `subject_type` | TEXT | NOT NULL |
| `subject_id` | TEXT | NOT NULL |
| `offer_id` | TEXT | NULL, FK `offers.id` ON DELETE SET NULL |
| `metadata_json` | TEXT | NOT NULL |
| `reason` | TEXT | NULL |
| `occurred_at` | TEXT | NOT NULL |
| `request_id` | TEXT | NOT NULL |
| `ip_hash` | TEXT | NULL |
| `user_agent_hash` | TEXT | NULL |

Audit actions are fixed strings: `USER_REGISTERED`, `LOGIN_SUCCEEDED`, `LOGIN_FAILED`, `LOGOUT`, `COMPANY_CREATED`, `MEMBERSHIP_CHANGED`, `OFFER_SUBMITTED`, `OFFER_ISSUED`, `ISSUANCE_VERSION_CREATED`, `DOCUMENT_UPLOADED`, `EXTRACTION_COMPLETED`, `EVIDENCE_RECORDED`, `AUTHENTICITY_CHANGED`, `LIFECYCLE_CHANGED`, `REVIEW_FLAG_CREATED`, `REVIEW_DECISION_RECORDED`, `CONSENT_REQUESTED`, `CONSENT_APPROVED`, `CONSENT_DENIED`, `CONSENT_REVOKED`, `COMPENSATION_DISCLOSED`, `VERIFICATION_REQUEST_CREATED`, `VERIFICATION_RESPONSE_RECORDED`, `FRAUD_REPORT_SUBMITTED`, `FRAUD_DECISION_RECORDED`, `APPEAL_SUBMITTED`, `APPEAL_DECIDED`.

### 10.8 Indexes and relationships

Indexes beyond primary/unique constraints:

```text
CREATE INDEX ix_offers_candidate_created       ON offers(candidate_user_id, created_at DESC);
CREATE INDEX ix_offers_company_created         ON offers(company_id, created_at DESC);
CREATE INDEX ix_offers_authenticity            ON offers(authenticity_status, lifecycle_status);
CREATE INDEX ix_offers_trust_id_search         ON offers(offer_trust_id);
CREATE INDEX ix_documents_offer                ON offer_documents(offer_id);
CREATE INDEX ix_documents_sha256               ON offer_documents(sha256);
CREATE INDEX ix_extracted_offer_field          ON offer_extracted_fields(offer_id, field_name);
CREATE INDEX ix_checks_offer_code              ON verification_checks(offer_id, check_code);
CREATE INDEX ix_evidence_offer_source          ON verification_evidence(offer_id, source_type, retrieved_at DESC);
CREATE INDEX ix_requests_company_state         ON verification_requests(company_id, state, expires_at);
CREATE INDEX ix_requests_offer                 ON verification_requests(offer_id);
CREATE INDEX ix_consents_candidate_state       ON consents(candidate_user_id, state, expires_at);
CREATE INDEX ix_consents_requester             ON consents(requester_user_id, state);
CREATE INDEX ix_review_flags_offer_state       ON review_flags(offer_id, state);
CREATE INDEX ix_fraud_reports_state            ON fraud_reports(state, created_at DESC);
CREATE INDEX ix_fraud_cases_reviewer           ON fraud_cases(assigned_reviewer_user_id, state);
CREATE INDEX ix_audit_occurred                 ON audit_logs(occurred_at DESC);
CREATE INDEX ix_audit_subject                  ON audit_logs(subject_type, subject_id);
CREATE INDEX ix_cache_expires                  ON external_cache(expires_at);
```

Relationships in one line: a `user` has one `candidate_profile` and many `company_memberships`, `offers`, `consents` and `audit_logs`; a `company` has many memberships, offers, issuance records and verification requests; an `offer` has many versions, documents, extracted fields, checks, Evidence, requests, Consents, review flags and Fraud Reports; a `fraud_report` has one `fraud_case`, which has one `appeal`.

### 10.9 Migrations

| File | Creates or changes |
| --- | --- |
| `0001_identity_and_companies.py` | `users`, `candidate_profiles`, `companies`, `company_memberships`, `session_revocations`, `id_counters`; seed confirmed Reviewer and Admin users in Supabase Auth from settings, then link local `users` rows |
| `0002_offers_and_documents.py` | `offers`, `offer_versions`, `offer_documents`, `offer_extracted_fields`, `issuance_records`; add indexes on candidate, company and trust ID |
| `0003_evidence_and_requests.py` | `verification_checks`, `verification_evidence`, `verification_requests`, `processing_jobs`; add evidence uniqueness and job state index |
| `0004_consent_and_fraud.py` | `consents`, `compensation_sharing_grants`, `review_flags`, `fraud_reports`, `fraud_cases`, `appeals`; add appeal uniqueness on case |
| `0005_audit_jobs_cache.py` | `audit_logs`, `external_cache`; add audit time and subject indexes |

Each migration has an `upgrade()` and `downgrade()` that reverses exactly its own changes. Alembic stamps the initial database at `0005` after all migrations run on a clean checkout. Seed data is applied by `backend/app/core/seed.py` through the same services used by the API, so Audit Log entries reflect seeding.

---

## 11. External integration specifications

### 11.1 GOVAPI — data.gov.in company-master snapshot

| Item | Contract |
| --- | --- |
| URL | `https://api.data.gov.in/resource/4dbe5667-7b6b-41d7-82af-211562424d9a` |
| Method | `GET` |
| Auth | Query parameter `api-key=<GOVAPI>` |
| Required query | `format=json`, `filters[CIN]=<exact CIN>` or `filters[CompanyName]=<exact legal name>`, `offset=<integer>`, `limit=<integer>` |
| Filter semantics | Exact and case-sensitive. No partial, fuzzy or lowercase matching is sent to the API. CIN is uppercased and outer whitespace is removed locally because CIN is a canonical identifier. Legal name is sent exactly as submitted. |
| Pagination | Start `offset=0`, `limit=100`; follow `total` until all records are read or 5 pages are reached. A snapshot match uses one exact record; multiple records produce `PARTIALLY_MATCHED` and a Review Flag. |
| Response fields consumed | CIN, CompanyName, category, class, registration date, registered address, company status, state, industrial classification, dataset metadata date |
| Timeouts | connect 3s, read 8s |
| Retries | At most 2 retries on 429/500/502/503/504 with 0.5s and 1.0s backoff |
| Caching | Cache key `govapi:{filter_name}:{exact_value}:{offset}:{limit}`, TTL 24 hours. Cache hits record `retrieved_at` of the original fetch and keep `snapshot_at`. |
| Limits | Response body capped at 2 MiB. Larger responses produce `NOT_AVAILABLE`. |
| Fallback | On exhaustion, write `verification_checks` result `NOT_AVAILABLE` with explanation `Company snapshot unavailable`; no fraud verdict, no status change. |
| Authority | Company Identity Evidence only. It cannot establish that a Company issued an Offer. Passport limitation always states: `Dated public snapshot from data.gov.in; not live MCA21 and not offer issuance evidence.` |

### 11.2 crt.sh certificate history

| Item | Contract |
| --- | --- |
| URL | `https://crt.sh/?q=<urlencoded domain>&output=json` and `https://crt.sh/?q=%25.<urlencoded domain>&output=json` |
| Method | `GET` |
| Auth | None |
| Timeouts | connect 3s, read 10s |
| Retries | At most 1 retry on 502/503/504 or timeout |
| Caching | Cache key `crtsh:{domain}` for both queries, TTL 7 days |
| Limits | Response body capped at 2 MiB and 500 rows; domains are taken only from submitted website or HR email domains |
| Fields consumed | `id`, `name_value`, `issuer_name`, `not_before`, `not_after`; unique names after splitting newline-delimited values |
| Fallback | Empty result -> `PASSED` for `CERTIFICATE_HISTORY` only when `PENDING_EXTERNAL_CONFIRMATION` is not needed, with statement `No public certificate history found`; timeout -> `NOT_AVAILABLE`. Neither creates a fraud verdict. |
| Authority | Supporting Evidence only. Certificate presence or absence never produces `VERIFIED` or `REJECTED`. |

### 11.3 DNS-over-HTTPS

| Item | Contract |
| --- | --- |
| Primary URL | `https://dns.google/resolve?name=<domain>&type=<A|AAAA|MX|TXT>` |
| Fallback URL | `https://cloudflare-dns.com/dns-query?name=<domain>&type=<A|AAAA|MX|TXT>` with header `Accept: application/dns-json` |
| Method | `GET` |
| Auth | None |
| Timeouts | connect 3s, read 5s |
| Retries | One retry on primary failure moves to fallback; no third call |
| Caching | Cache key `dns:{type}:{domain}`, TTL 1 hour |
| Limits | Record types limited to `A`, `AAAA`, `MX`, `TXT`; TXT values are capped at 4 KiB total |
| Fallback | Both providers unavailable -> `DOMAIN_PRESENT = NOT_AVAILABLE`. `NXDOMAIN` -> `FAILED` for `DOMAIN_PRESENT` with statement `Domain did not resolve`; no fraud verdict. |
| Authority | Supporting Evidence for `HR_EMAIL_DOMAIN` and `DOMAIN_PRESENT` only. |

### 11.4 RDAP

| Item | Contract |
| --- | --- |
| Bootstrap URL | `https://data.iana.org/rdap/dns.json`, cached 30 days |
| Domain URL pattern | `<rdap_base_url>/domain/<domain>` where `rdap_base_url` is selected from the IANA bootstrap file for the domain TLD |
| Method | `GET` |
| Auth | None |
| Headers | `Accept: application/rdap+json` |
| Timeouts | connect 3s, read 8s |
| Retries | At most 1 retry on 429/502/503/504 |
| Caching | Bootstrap 30 days; domain response 24 hours under `rdap:{domain}` |
| Limits | Response body capped at 2 MiB |
| Fields consumed | `ldhName`, `events` with `eventAction` registration and expiration, `entities` with registrar roles, `status` |
| Fallback | No bootstrap entry, 404, or timeout -> `RDAP_PRESENT = NOT_AVAILABLE` with explanation. No fraud verdict. |
| Authority | Supporting Evidence about domain registration only. |

### 11.5 ADAPI — Adaption Labs document ingestion

| Item | Contract |
| --- | --- |
| Transport | Official Adaption Labs Python SDK. The adapter calls SDK methods for file upload, preprocessing quote, per-document extraction start, and extraction result retrieval. The SDK resolves endpoint paths; `ADAPI_BASE_URL` overrides the SDK root when the SDK configuration requires it. |
| Auth | `Authorization: Bearer <ADAPI>` supplied through the SDK client configuration |
| Accepted inputs | `application/pdf`, `image/png`, `image/jpeg`; maximum `UPLOAD_MAX_BYTES` (default 10 MiB) |
| Quote step | `POST /api/v1/offers/ingest/quote` calls the SDK preprocessing quote with file metadata. The response states estimated pages and credits. Extraction is rejected with `EXTERNAL_QUOTE_REQUIRED` without a quote ID that has not expired. |
| Extraction step | `POST /api/v1/offers/ingest` uploads the private file, starts extraction for that document, and records `quote_id` and `credits` in `offer_documents`. The worker polls the SDK result with a 1.5s client interval and a 90s server budget. |
| Timeouts | connect 5s, read 60s per SDK call |
| Retries | At most 1 retry on 429/500/502/503/504 |
| Caching | Extraction result cached by SHA-256 for 24 hours in `external_cache`; quote responses are not cached |
| Limits | One document per Offer in the first build; result payload capped at 2 MiB; raw response stored in `EVIDENCE_STORE_DIR` |
| Fallback | Quote failure, credit failure, extraction failure or timeout -> `EXTERNAL_UNAVAILABLE` or `PROCESSING_FAILED`; structured entry remains fully available and no extracted values are invented |
| Authority | Document Ingestion only. Extracted content is candidate-supplied text until OpenCode maps it and rules check it. |

### 11.6 OpenCode inference

| Item | Contract |
| --- | --- |
| URL | `https://opencode.ai/inference/openai/v1/chat/completions` |
| Method | `POST` |
| Auth | `Authorization: Bearer <OPENCODEAPI>` |
| Primary model | `beam-free` |
| Fallback model | `gpt-5-nano`, used only when the primary response status is `403` or `429` |
| Request | OpenAI-compatible chat completion with a system prompt that requires strict JSON matching `OfferMappingSchema` version `1`; temperature `0`; `max_tokens` 1200; user content contains only ADAPI-extracted text and the allowed field list |
| Response parsing | Parse JSON strictly; reject Markdown fences, comments, extra keys and non-string values before mapping to `offer_extracted_fields`. A parse failure writes `LLM_ANOMALY = NOT_AVAILABLE` and keeps structured entry available. |
| Timeouts | connect 3s, read 20s |
| Retries | No retry for `beam-free`; one fallback call to `gpt-5-nano` on 403/429; no fallback on other statuses |
| Caching | Key `opencode:{sha256(normalized_input)}:{model}:v1`, TTL 1 hour |
| Limits | Input text capped at 40 KiB; output capped at 1200 tokens |
| Evidence | Store `model_name`, `prompt_version`, raw response reference, input hash and `limitation: Model output is extraction assistance, not verification authority.` |
| Known behavior | A live strict-JSON test on 29 November 2026 returned `429 FreeUsageLimitError` from `beam-free`; the fallback is therefore required and exercised in tests. |
| Authority | None for verification. The model cannot invent Evidence, set Authenticity Status or decide a fraud finding. |

### 11.7 Shared integration behavior

- All integrations use one shared httpx client factory with the timeouts and retry policy above.
- A successful empty result and a failed request are different: empty writes an explicit result with a statement; failure writes `NOT_AVAILABLE`.
- Raw responses are stored only for allowed Evidence sources and never contain secrets.
- One integration failure never blocks another check; the Evidence service runs checks independently and records each outcome.

---

## 12. Decision engine

### 12.1 Required fields for authenticity

The required field set for an Offer is: `company_legal_name`, `candidate_full_name`, `job_title`, `currency`, `issue_date`, `offer_trust_id`. Compensation fields are required only when the corresponding confirmation request asked for them. Absent fields stay `null`, appear as `Not available`, and reduce the decision to `PARTIALLY_VERIFIED` when an authority confirmed the rest.

### 12.2 Authority ranking

1. Authenticated issuance record from an Enrolled Company, created by an active authorized HR User.
2. Authenticated Company Confirmation from the recipient Company's active HR User through a Verification Request.
3. Reviewer decision with recorded reason.
4. Candidate-provided values, GOVAPI snapshot, DNS, RDAP, crt.sh, document hash, PDF metadata and LLM anomaly explanations: supporting Evidence only.

### 12.3 Rule order

```text
INPUT: offer, checks, evidence_rows, confirmation_response, now

1. RUN deterministic checks in this order:
   1.1 field completeness and format validation
   1.2 compensation arithmetic (fixed + variable + bonus + other == CTC when all present)
   1.3 date consistency (issue <= deadline, issue <= joining, expiry from deadline)
   1.4 document hash and metadata inspection (Evidence only)
   1.5 exact duplicate OfferTrust ID and duplicate document SHA-256 -> Review Flag
   1.6 GOVAPI snapshot exact CIN and exact legal name checks
   1.7 DNS, RDAP and crt.sh supporting checks
   1.8 OpenCode extracted-field consistency (Evidence only)

2. IF any authorized issuance record exists AND all required fields match it:
      RETURN VERIFIED, reason=ISSUANCE_RECORD_MATCH
   ELSE IF issuance record matches some but not all required fields:
      CREATE Review Flag ISSUANCE_FIELD_MISMATCH
      IF a company-contact request is outstanding:
          RETURN PENDING_VERIFICATION, reason=ISSUANCE_PARTIAL_MATCH
      ELSE
          RETURN PARTIALLY_VERIFIED, reason=ISSUANCE_PARTIAL_MATCH

3. IF a Company Confirmation response exists AND outcome=CONFIRMED AND all requested fields are in confirmed_fields:
      RETURN VERIFIED, reason=COMPANY_CONFIRMATION

4. IF a Company Confirmation response exists AND outcome=PARTIALLY_CONFIRMED AND at least one requested field is confirmed:
      RETURN PARTIALLY_VERIFIED, reason=COMPANY_CONFIRMATION_PARTIAL

5. IF a Company Confirmation response exists AND outcome=DENIED:
      CREATE Review Flag AUTHENTICATED_DENIAL
      RETURN PENDING_VERIFICATION, reason=DENIAL_AWAITING_REVIEW
      NOTE: REJECTED is set only by rule 8.

6. IF a Company Confirmation response exists AND outcome=UNABLE_TO_VERIFY:
      IF request not expired:
          RETURN PENDING_VERIFICATION, reason=COMPANY_UNABLE_TO_VERIFY
      ELSE
          RETURN UNVERIFIABLE, reason=CONFIRMATION_TIMEOUT

7. IF an outstanding Verification Request exists AND now < expires_at:
      RETURN PENDING_VERIFICATION, reason=CONFIRMATION_OUTSTANDING
   ELSE IF a Verification Request expired without response:
      RETURN UNVERIFIABLE, reason=CONFIRMATION_TIMEOUT
   ELSE IF only supporting Evidence exists:
      RETURN PENDING_VERIFICATION, reason=SUPPORTING_EVIDENCE_ONLY
   ELSE:
      RETURN UNVERIFIABLE, reason=NO_AUTHORITY_EVIDENCE

8. IF a Reviewer decision record exists with decision=REJECT_OFFER and reason present:
      RETURN REJECTED, reason=REVIEWER_REJECTION
   ELSE IF a Reviewer decision record exists with decision=CLEAR_REVIEW_FLAG:
      CLEAR related Review Flag and keep the status produced by rules 1-7.

9. NEVER set VERIFIED from GOVAPI, DNS, RDAP, crt.sh, document hash, PDF metadata, LLM output,
   similarity, non-response, or absence of a duplicate.
   NEVER set REJECTED automatically.
   NEVER change Lifecycle Status in this function.
```

Rule 8 is evaluated as an override after rules 1–7 so that a reviewer's recorded rejection wins over earlier supporting Evidence, while a cleared flag does not create verification authority by itself. Every transition writes one `audit_logs` row with `action=AUTHENTICITY_CHANGED`, previous and new status in `metadata_json`, a reason code and the `request_id`. Recomputing the same status writes no Audit Log row.

### 12.4 Status axis rules

| Axis | Values | Writer | Notes |
| --- | --- | --- | --- |
| Authenticity | `VERIFIED`, `PARTIALLY_VERIFIED`, `PENDING_VERIFICATION`, `UNVERIFIABLE`, `REJECTED` | Decision engine only | `Suspicious` is never a value here |
| Lifecycle | `OFFERED`, `ACCEPTED`, `DECLINED`, `WITHDRAWN`, `JOINED`, `EXPIRED` | Offer service or expiry job | `EXPIRED` changes nothing about authenticity |
| Processing | `QUEUED`, `PROCESSING`, `COMPLETED`, `FAILED` | Worker runner | Failed processing leaves authenticity unchanged |
| Review Flag | reason code plus `OPEN`, `CLEARED`, `ESCALATED` | Rules, HR denial, Fraud service | Never shown as a status badge |

### 12.5 Timeout handling

`EXPIRE_REQUEST` jobs run every 15 minutes through the in-process scheduler started with the FastAPI app. A job selects `verification_requests` where `state = AWAITING_RESPONSE` and `expires_at < now`, sets state `EXPIRED`, records `verification_checks` with `COMPANY_CONFIRMATION = NOT_AVAILABLE`, invokes the decision engine and writes an Audit Log row. The result is `UNVERIFIABLE`, never `REJECTED`.

---

## 13. Evidence model

### 13.1 Evidence row contract

Every `verification_evidence` row records:

- `source_type`: one of the nine allowed sources.
- `source_ref`: a stable identifier such as the GOVAPI resource URL plus filter, crt.sh query, DNS query, RDAP domain, document ID with SHA-256, LLM request hash, issuance record ID, Verification Request ID or review decision ID.
- `field_name`: the Offer field the Evidence speaks to, or `null` for a whole-document observation.
- `observed_value`: the value as returned by the source, kept as text.
- `summary`: plain language explanation, for example `CIN matched the dated company snapshot`.
- `limitation`: what this Evidence cannot establish, required on every row.
- `retrieved_at` and optional `snapshot_at`.
- `raw_ref`: private store path for the allowed raw response, or `null`.
- `model_name` and `prompt_version` for LLM rows.

### 13.2 Check result vocabulary

`NOT_CHECKED`, `PASSED`, `FAILED`, `PARTIALLY_MATCHED`, `PENDING_EXTERNAL_CONFIRMATION`, `NOT_AVAILABLE`, `NOT_APPLICABLE`. Each check row also carries `expected_json`, `observed_json` and `explanation`. A check result is not an Authenticity Status.

### 13.3 Passport projection

The Passport groups checks into three lists:

1. **What is verified**: checks with `PASSED` whose source is an authority or a directly observed local fact, each with source and time.
2. **What is not verified**: checks with `NOT_CHECKED`, `NOT_AVAILABLE`, `PENDING_EXTERNAL_CONFIRMATION` or `PARTIALLY_MATCHED`, each with the limitation.
3. **Evidence**: field-level rows with submitted value, result, source and observed time.

Compensation values appear only when the caller has an active grant. The Passport never exposes the original document or reviewer notes. It always includes the snapshot caveat and the statement that public domain Evidence cannot prove issuance.

### 13.4 Raw evidence storage

Raw integration responses are written to `EVIDENCE_STORE_DIR/<yyyy>/<mm>/<uuid>.json` with permissions `0600`. `raw_ref` stores the relative path. PII in raw LLM inputs is limited to fields already submitted by the Candidate; secrets and cookies are never written.

---

## 14. File storage design

- Directory layout: `data/documents/<yyyy>/<mm>/<random-uuid>.<ext>` and `data/evidence/<yyyy>/<mm>/<random-uuid>.json`.
- Directory permissions are `0700`; file permissions are `0600`. The directory is outside any static mount and is never served by Vite or FastAPI static files.
- Storage key is UUIDv4 plus the extension derived from the validated MIME type. The original filename is stored only as metadata and is never used in a path.
- Writes are atomic: write to `<key>.tmp`, fsync, then rename to `<key>`. A failed write removes the temporary file.
- SHA-256 is computed during the write and compared with the client-provided digest. A mismatch returns `VALIDATION_FAILED`.
- Upload validation: MIME type from the allowlist, size <= `UPLOAD_MAX_BYTES`, non-empty file, and page count from PyMuPDF for PDFs. PyMuPDF reads metadata and page count only; no text extraction occurs in OfferTrust.
- Downloads pass through `GET /api/v1/offers/{id}/documents/{document_id}/download` with `Cache-Control: no-store`, authorization checks and an Audit Log entry.
- Deletion is not exposed by the API in the first build. Retention is one local workspace lifetime; backups of `data/` include documents and evidence together.

---

## 15. Security implementation

### 15.1 Passwords and sessions

- Supabase Auth owns password hashing, confirmation and reset. FastAPI calls `/auth/v1/token?grant_type=password` with `SUPABASE_PUBLISHABLE_KEY`, stores refresh tokens server-side in `auth_sessions`, and issues a short-lived app JWT in an HttpOnly cookie. `SUPABASE_SECRET_KEY` is used only for admin actions such as creating confirmed seed users. Supabase access tokens may also be verified against `SUPABASE_JWKS_URL` for service-to-service paths.
- Password input must be at least 12 characters and is rejected by Pydantic before hashing. Failed login responses are always `401 AUTH_INVALID_CREDENTIALS` with the message `Email or password is incorrect.`.
- Login throttling is per email and per IP in an in-process counter: 5 failures in 15 minutes locks that email for 30 minutes. Counters reset on process restart, which is acceptable for the local build.
- JWTs use HS256 with `JWT_SECRET`, issuer `offertrust`, audience `offertrust-api`, and `jti`. `exp` equals `SESSION_TTL_MINUTES`. Logout inserts the `jti` into `session_revocations`; every authenticated request checks that table.
- The session cookie is HttpOnly, `SameSite=Lax`, `Path=/`, `Secure` when `COOKIE_SECURE=true`. Tokens are never placed in local storage or URL query strings.
- CSRF uses a signed double-submit cookie bound to the session `jti`; comparison uses `hmac.compare_digest`. Every mutating endpoint depends on the CSRF check.

### 15.2 Authorization matrix

| Capability | Candidate | HR Issuer/Verifier | Company Admin | Reviewer | Admin |
| --- | --- | --- | --- | --- | --- |
| Self-register | Yes | No | No | No | No |
| Submit own Offer | Yes | No | No | No | No |
| Issue Offer for own Company | No | Yes | Yes | No | No |
| Read own Offer / Passport | Yes | No | No | Assigned case only | Yes |
| Read Company Offer / Passport | No | Yes, own Company only | Yes, own Company only | Assigned case only | Yes |
| Respond to Verification Request | No | Yes, recipient Company only | Yes, recipient Company only | No | No |
| Request compensation sharing | No | Yes, by OfferTrust ID | Yes | No | No |
| Approve or revoke Consent | Yes, own Consent only | No | No | No | No |
| View compensation | Own Offer | Only active grant fields | Only active grant fields | Assigned case need | Audit need |
| Manage HR membership | No | No | Yes, own Company | No | Yes |
| Decide review case | No | No | No | Yes | Yes |
| Read restricted registry | No | No | No | Assigned case only | Yes |
| Read Audit Log | Own actions | Own Company actions | Own Company actions | Assigned case actions | All |

Server-side enforcement uses dependency functions, not frontend conditionals. A hidden button is never the control.

### 15.3 Tenant and field isolation

- Repository methods for Offers require `candidate_user_id` or `company_id`; there is no `get_offer_by_id` without scope.
- A `401`/`403` response never reveals whether an ID belongs to another tenant; direct reads use `NOT_FOUND`.
- HR users hold exactly one `company_id` through an active membership. Changing membership requires Company Admin or Admin action and writes an Audit Log row.
- Compensation serialization goes through `visible_fields` derived from active grants. A field absent from `visible_fields` is removed from the response object, not set to a masked string that could be reversed.
- Reviewer responses exclude Candidate contact details unless the assigned case requires them; internal reviewer notes are never serialized to Candidate or HR response models.
- Fraud registry endpoints require case assignment or Admin role and return `REGISTRY_RESTRICTED` otherwise. No Candidate, HR or public route queries the registry.

### 15.4 Transport, input and secrets

- Sensitive responses use `Cache-Control: no-store`. Security headers: `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, and a Content Security Policy that allows only the frontend origin in the deployed configuration.
- SQLAlchemy parameter binding is used for all queries. No SQL string is built from user input.
- All request bodies are Pydantic models with `extra="forbid"`. File names are metadata only; storage keys are generated server-side.
- `GOVAPI`, `ADAPI`, `OPENCODEAPI` and `JWT_SECRET` are read from `.env`, held only in the backend settings object, and excluded by `.gitignore`. `.env.example` contains names with empty values.
- Secrets are redacted from logs and error responses. Integration exception messages are replaced with the source name and status code before they reach a client.
- External calls use pinned URLs from configuration and never follow a URL supplied by a request body.

---

## 16. Logging and audit implementation

### 16.1 Application logs

- `core/logging.py` configures structured JSON logs with fields `timestamp`, `level`, `request_id`, `method`, `path`, `status`, `duration_ms`, `user_id_hash`, `event`, `source`, `message`.
- A request middleware creates a UUID `request_id`, returns it in `X-Request-ID`, and includes it in the error envelope.
- Log levels: `INFO` for requests and state changes, `WARNING` for integration fallbacks and retries, `ERROR` for failed jobs and unhandled exceptions.
- Banned from logs: passwords, JWTs, CSRF tokens, API keys, full Offer Letter text, full compensation values. Compensation appears only as a field name in disclosure audit rows, never as an amount in application logs.

### 16.2 Audit Log rows

`audit_service.append()` writes immutable rows. It is called inside the same transaction as the state change it records. Required metadata per action:

| Action | Metadata |
| --- | --- |
| `LOGIN_SUCCEEDED`, `LOGIN_FAILED` | role, IP hash, user agent hash; no password |
| `OFFER_SUBMITTED` | `offer_trust_id`, `submission_source`, field names submitted |
| `OFFER_ISSUED` | `offer_trust_id`, `company_id`, `issuer_user_id`, issued field names |
| `AUTHENTICITY_CHANGED` | previous status, new status, reason code, decision rule number |
| `LIFECYCLE_CHANGED` | previous status, new status, actor role |
| `EVIDENCE_RECORDED` | source type, check code, `source_ref`, result |
| `COMPENSATION_DISCLOSED` | `consent_id`, `grant_id`, field names, requester user ID |
| `CONSENT_APPROVED`, `CONSENT_DENIED`, `CONSENT_REVOKED` | requested and approved field names, expiry |
| `VERIFICATION_REQUEST_CREATED`, `VERIFICATION_RESPONSE_RECORDED` | `request_id`, requested fields, confirmed fields, outcome |
| `REVIEW_DECISION_RECORDED` | review flag ID, decision, reason |
| `FRAUD_DECISION_RECORDED`, `APPEAL_DECIDED` | case ID, decision, reason |

Audit rows are never updated or deleted through the API. `/api/v1/admin/audit-logs` filters and reads only.

### 16.3 Error handling

- Domain exceptions map to the error codes in Section 9.2 through one FastAPI exception handler. Unknown code/status pairs become `500 PROCESSING_FAILED`.
- Every error response includes a server-validated UUID `request_id` in both the envelope and `X-Request-ID`.
- Unexpected exceptions return `500` with a generic message and the `request_id`; the redacted traceback goes only to application logs.
- Validation details contain only `loc`, `type` and an allowlisted `msg`; raw input and validator context are not returned.
- External failures are converted to Evidence and `502` only when they block the endpoint. In background jobs they become `FAILED` jobs with `error_json`.
- A failed job records `code`, `message`, `source`, `action`, `job_id`, `request_id` and `attempt`. The code is `PROCESSING_FAILED`; source is `WORKER` or `ADAPI`.
- The UI shows the safe cause, next action, code and request or job correlation. Validation details use a collapsible control. Login and tenant-hiding errors do not render backend details.
- API responses never include stack traces, secrets or raw external responses.

---

## 17. Test strategy and fixtures

### 17.1 Test layers

| Layer | Tool | Coverage |
| --- | --- | --- |
| Unit | pytest | Rules, status transitions, money parsing, normalisation, date checks, Evidence result mapping, XState guard inputs where shared with backend semantics |
| API | pytest + FastAPI `TestClient` + SQLite temp DB | Full endpoint contract, auth, CSRF, tenant isolation, error codes, response field omission |
| Integration | pytest + httpx `MockTransport` | GOVAPI query construction and pagination, crt.sh encoding, DNS fallback, RDAP bootstrap, ADAPI SDK calls, OpenCode primary/fallback and strict-JSON parsing |
| Worker | pytest | Job state transitions, retry limit, idempotent Evidence writes, expiry job, restart requeue |
| Frontend | Vitest + React Testing Library | Machine transitions, field-level Consent UI, status text, hidden compensation fields |
| End-to-end | Playwright | Scenario A, Scenario B, keyboard-only login/submission/Consent, mobile viewport |
| Accessibility | axe-core in Playwright | AA contrast, labels, focus visibility, dialog focus return, live regions |

### 17.2 Seed fixtures

| Fixture | Content |
| --- | --- |
| `users.json` | Candidate `asha@example.com`; HR `priya@acmetech.example` with Company Admin membership; HR `meera@northstar.example` with Issuer membership; seeded Reviewer and Admin |
| `companies.json` | Enrolled `Acme Technologies Private Limited`, CIN `U72900MP2020PTC123456`; Non-Enrolled `Northstar Labs` submitted as free text with no `company_id` |
| `offers.json` | `OT-2026-000001` Acme/Software Engineer/Asha with `VERIFIED`; `OT-2026-000002` Northstar/Product Analyst/Asha with `PENDING_VERIFICATION`; `OT-2026-000003` Delta Works/UX Designer with open Consent; `OT-2026-000004` Orbit Systems/Data Engineer with `UNVERIFIABLE` |
| `govapi.json` | Exact CIN match for Acme with dataset date `2026-10-13`; no match for Orbit; two records for a duplicate-CIN fixture |
| `adapi.json` | One-page PDF quote of 2 credits; extracted fields for CIN, role, candidate name, CTC, fixed and variable pay; a failure response with `403` |
| `opencode.json` | Valid strict-JSON mapping from `beam-free`; `429 FreeUsageLimitError` for `beam-free` followed by valid strict JSON from `gpt-5-nano`; malformed JSON fixture |
| `domain.json` | crt.sh records for `northstar.example`, empty crt.sh result, DNS `NOERROR` and `NXDOMAIN`, IANA bootstrap snapshot, RDAP record and 404 |

### 17.3 Decision fixture expectations

| Fixture | Expected Authenticity Status |
| --- | --- |
| Authenticated issuance record matches required fields | `VERIFIED` |
| Issuance record matches but uploaded candidate differs | `PENDING_VERIFICATION` plus `CANDIDATE_MISMATCH` Review Flag |
| Authenticated confirmation confirms required fields | `VERIFIED` |
| Confirmation confirms Offer but withholds compensation | `PARTIALLY_VERIFIED` |
| Authenticated denial awaits review | `PENDING_VERIFICATION` plus `AUTHENTICATED_DENIAL` Review Flag |
| Reviewer records reliable denial finding | `REJECTED` |
| No response after timeout | `UNVERIFIABLE` |
| crt.sh timeout or no records | No fraud verdict; Evidence `NOT_AVAILABLE` or empty result |
| Same Offer ID across Candidates | `DUPLICATE_OFFER_ID` Review Flag, no registry entry |
| Verified Offer later expires | Lifecycle `EXPIRED`, Authenticity stays `VERIFIED` |
| Verified Offer later withdrawn | Lifecycle `WITHDRAWN`, Authenticity history preserved |
| GOVAPI snapshot match only | `PENDING_VERIFICATION` or `UNVERIFIABLE` by rule 7; never `VERIFIED` |
| LLM anomaly flag only | No Authenticity change; Review Flag `LLM_ANOMALY` |
| ADAPI failure with structured entry available | Structured submission succeeds; no invented fields |

### 17.4 Acceptance checks

- Candidate and HR login work with role separation and generic failure messages.
- Company A HR cannot read Company B data; direct IDs return `NOT_FOUND`.
- Candidate cannot read another Candidate's Offer.
- Compensation is absent from responses without an active grant and every disclosure has an Audit Log row.
- Every consequential status change has an Audit Log row with a reason.
- External service failure does not create a fraud verdict.
- ADAPI failure does not block structured entry.
- GOVAPI filters are exact and case-sensitive; snapshot caveat appears in every Passport.
- OpenCode fallback occurs only on 403/429 and the model used is stored in Evidence.
- `Suspicious` never appears as a status; `EXPIRED` affects Lifecycle only.
- Keyboard-only completion works for login, submission and Consent; mobile viewport supports the Candidate journey.

---

## 18. Local build and run instructions

### 18.1 Prerequisites

- Python 3.11 or newer with `uv`
- Node.js 20 or newer with npm
- Working values for `GOVAPI`, `ADAPI` and `OPENCODEAPI`
- No external database, broker, cache or object store

### 18.2 Backend

```bash
cd backend
uv venv
source .venv/bin/activate
uv pip install -e '.[dev]'
cd ..
cp .env.example .env
# Set GOVAPI, ADAPI, OPENCODEAPI and JWT_SECRET in .env
cd backend
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Database setup before the first request:

```bash
cd backend
alembic upgrade head
python -m app.core.seed
```

`app.core.seed` creates the directory structure under `data/`, inserts Reviewer and Admin accounts with passwords from settings, and inserts display-ID counters. Seeded credentials are printed once to the terminal and never added to the repository.

Backend tests:

```bash
cd backend
pytest -q tests/unit tests/api tests/integration
```

### 18.3 Frontend

```bash
cd frontend
npm install
npm run dev
```

The Vite dev server runs at `http://localhost:5173` and proxies `/api` to `http://127.0.0.1:8000`. API clients always send credentials and the CSRF header.

Frontend tests:

```bash
cd frontend
npm run test
npm run test:e2e
```

### 18.4 Demo walkthrough

**Scenario A — Enrolled Company**

1. Sign in as the seeded Company Admin, open `/hr`, and create the Acme profile if it is not seeded.
2. Issue an Offer for `asha@example.com` with CTC `120000000`, fixed `100000000`, variable `20000000`, job title `Software Engineer`, issue date `2026-11-29`.
3. Sign in as Candidate Asha, submit the same fields through `POST /api/v1/offers/structured`.
4. Open the Passport and confirm `VERIFIED`, `OFFERED`, `COMPLETED`, and Evidence from the issuance record and GOVAPI snapshot.
5. As HR, request `company_legal_name` and `ctc_paise`; as Candidate, approve only those fields; confirm HR sees them and that `COMPENSATION_DISCLOSED` is in the Audit Log.

**Scenario B — Non-Enrolled Company**

1. Sign in as Candidate Asha and submit a Northstar Labs offer with CIN `U72900KA2021PTC234567`.
2. Confirm Evidence rows for GOVAPI, DNS, RDAP and crt.sh with source and time; status stays `PENDING_VERIFICATION`.
3. Approve company-contact Consent and create the Verification Request to `hr@northstar.example`.
4. Sign in as Northstar HR and respond `PARTIALLY_CONFIRMED` without compensation; status becomes `PARTIALLY_VERIFIED`.
5. In a fresh fixture, let a request expire; confirm status `UNVERIFIABLE`, no `REJECTED`, and an Audit Log row for the expiry.

---

## 19. Implementation phases and acceptance gates

| Phase | Deliverables | Gate |
| --- | --- | --- |
| 0 — Baseline and contracts | This SRD reviewed; `.env.example`; folder structure; Pydantic schemas and enums; Alembic skeleton | All API schemas import; migration `0001` applies to a clean SQLite file; no secret values tracked |
| 1 — Identity and tenancy | Auth service, Supabase Auth, app JWT cookies, CSRF, company membership, Admin seed, `/auth/*` and `/companies/*` | API tests pass for login, logout, role separation, Company A vs Company B isolation, CSRF rejection |
| 2 — Offers and issuance | Offer tables, OfferTrust IDs, structured entry, HR issuance, versions, lifecycle transitions | Scenario A data can be created; lifecycle tests pass; only Offer service writes Lifecycle Status |
| 3 — Evidence and decision engine | GOVAPI, DNS, RDAP, crt.sh adapters, check codes, Evidence rows, deterministic rules, review flags, Passport | All decision fixtures in Section 17.3 pass; GOVAPI-only evidence never yields `VERIFIED`; external failures never yield `REJECTED` |
| 4 — Ingestion and OpenCode | ADAPI quote and extraction, private file store, strict JSON mapping, fallback model, extracted-field review | Quote shown before credits are used; 403/429 fallback test passes; structured entry works when ADAPI is unavailable |
| 5 — Consent and confirmation | Consent requests, field-level decisions, revocation, disclosure grants, Verification Request create/respond/expire | Scenario B reaches `PENDING_VERIFICATION`, `PARTIALLY_VERIFIED` and `UNVERIFIABLE` as specified; compensation is absent without a grant |
| 6 — Fraud, review and audit | Review decisions, Fraud Reports, restricted registry, appeals, Audit Log API | No automatic blacklisting path exists; every finding and appeal has a recorded reason; registry endpoints reject unauthorized roles |
| 7 — Frontend and acceptance | All routes, four XState machines, responsive layout, accessibility, two Playwright demos | UI acceptance criteria in `docs/design/uiux.md` pass; keyboard-only login/submission/Consent and mobile Candidate journey pass |
| 8 — Hardening and handoff | Timeouts, caches, restart requeue, error handling, structured logs, final test run | Full pytest and Playwright suites pass on a clean database; `.env` secrets remain untracked; both demo paths replay from seed |

A phase gate is passed only when its tests and the earlier acceptance checks still pass. Adding Celery, Redis, Inngest, live MCA21 access, in-house OCR, public blacklisting or automatic fraud findings requires a new ADR and an update to this SRD before implementation.

---

## Appendix A — Offer field dictionary

| Field | API name | Type | Required | Verification authority |
| --- | --- | --- | --- | --- |
| Company legal name | `company_legal_name` | string | Yes | GOVAPI snapshot + issuance record or Company Confirmation |
| CIN | `cin` | string | No | GOVAPI snapshot exact match + issuance record or Company Confirmation |
| GSTIN | `gstin` | string | No | Company Confirmation only; no public check in this build |
| Website | `website` | string | No | DNS, RDAP and crt.sh supporting Evidence |
| HR email | `hr_email` | string | No | Domain support plus authenticated Company Confirmation |
| Candidate name | `candidate_full_name` | string | Yes | Candidate profile + issuance record or Company Confirmation |
| Job title | `job_title` | string | Yes | Issuance record or Company Confirmation |
| Department | `department` | string | No | Issuance record or Company Confirmation |
| Employment type | `employment_type` | enum | No | Issuance record or Company Confirmation |
| Work mode | `work_mode` | enum | No | Issuance record or Company Confirmation |
| Currency | `currency` | enum `INR` | Yes | Issuance record or Company Confirmation |
| Total CTC | `ctc_paise` | integer paise | No | Issuance record or Company Confirmation; consent-gated for HR |
| Fixed pay | `fixed_paise` | integer paise | No | Issuance record or Company Confirmation; consent-gated for HR |
| Variable pay | `variable_paise` | integer paise | No | Issuance record or Company Confirmation; consent-gated for HR |
| Joining bonus | `joining_bonus_paise` | integer paise | No | Issuance record or Company Confirmation; consent-gated for HR |
| Other components | `other_components_paise` | integer paise | No | Issuance record or Company Confirmation; consent-gated for HR |
| Issue date | `issue_date` | date | Yes | Issuance record or Company Confirmation |
| Acceptance deadline | `acceptance_deadline` | date | No | Issuance record or Company Confirmation; drives Lifecycle `EXPIRED` |
| Joining date | `joining_date` | date | No | Issuance record or Company Confirmation |
| OfferTrust ID | `offer_trust_id` | string | Yes | Generated by OfferTrust; duplicate check creates Review Flag only |

## 22. Deployment and persistence decision
## 22. Deployment and persistence decision

Deployment target is not yet fixed. The implementation keeps persistence behind settings and repositories so it can run in two modes without changing domain code.

### 22.1 Local or persistent-volume mode

- `DATABASE_URL=sqlite:///data/offertrust.sqlite3` or a mounted absolute path for local fallback mode.
- `DOCUMENT_STORE_PATH` points to a private directory on the same persistent volume.
- Alembic migrations run at deployment or container start.
- Suitable for a VPS, a single container with a mounted volume, or a local demo.

### 22.2 Managed database mode

- `DATABASE_URL=postgresql://...` from Supabase Postgres with the database password and, where available, connection pooling.
- SQLAlchemy repositories remain unchanged.
- Alembic must use the PostgreSQL-compatible schema rules from section 10.1.
- Document files must move to Supabase Storage with a configured bucket, or ADAPI ingestion must be disabled until the bucket exists.

### 22.3 Ephemeral mode is not supported

Serverless functions and containers with ephemeral filesystems must not use SQLite or local document storage. A restart would erase submitted Offers, Evidence, Consents and Audit Logs.

Acceptance gate: after deploying to the chosen host, issue an Offer, restart the backend, sign in as HR and Candidate, and confirm the Offer, Evidence, statuses and Audit Log remain unchanged.

## 23. Supabase Auth implementation

### 23.1 Environment contract

- `SUPABASE_URL`: project URL.
- `SUPABASE_PUBLISHABLE_KEY`: normal Auth calls from FastAPI; may be used by the frontend only if a direct Supabase session flow is added later.
- `SUPABASE_SECRET_KEY`: server-only admin API key for user creation, invite and delete operations, and REST access.
- `SUPABASE_JWKS_URL`: JWKS endpoint for verifying Supabase-issued JWTs when a bearer-token path is needed.
- `DATABASE_URL`: Supabase pooled Postgres connection string for runtime; local SQLite fallback when absent. Normalize by removing `pgbouncer=true`.
- `DIRECT_URL`: Supabase direct Postgres connection string used by Alembic migrations.
- `SUPABASE_STORAGE_BUCKET`: private bucket name for deployed document storage.
- `APP_JWT_SECRET`: signs OfferTrust's app session cookie.

Verified connectivity on 29 November 2026: Auth settings returned 200, JWKS returned 200 with one EC key, REST required the secret key. Signup is enabled; email confirmation is enabled.

### 23.2 Login sequence

1. Browser posts email and password to `/api/v1/auth/login` with a CSRF token.
2. FastAPI calls Supabase Auth password grant using `SUPABASE_PUBLISHABLE_KEY`.
3. Supabase returns access and refresh tokens.
4. FastAPI creates an `auth_sessions` record with the refresh token stored server-side.
5. FastAPI sets a short-lived app JWT in an HttpOnly, SameSite cookie.
6. All later requests use the app cookie. FastAPI resolves roles and Company membership from local `users` and `company_memberships`.
7. Logout deletes the session and calls Supabase sign-out where applicable.

### 23.3 Registration and HR membership

- Candidate self-registration calls Supabase sign-up, then creates `users` and `candidate_profiles`. Because email confirmation is enabled, demo Candidates are seeded as confirmed users.
- HR cannot self-register. Company Admin creates the Supabase user or invite, then assigns Company membership and role.
- Reviewer and Admin are seeded by deployment configuration.

### 23.4 Token verification

Primary verification is the app JWT cookie. Supabase access tokens are verified against `SUPABASE_JWKS_URL` only for service-to-service or future direct-Supabase flows. No Supabase refresh token is sent to the browser.

Supabase implementation status on 29 November 2026: Supabase Auth and JWKS endpoints are reachable with the supplied keys. REST requires the secret key. A `DATABASE_URL` containing the PostgreSQL connection credentials and a Supabase Storage bucket name are still required; until then, only local SQLite/private-directory mode is runnable.

## 24. Supabase Postgres connection normalization
## 24. Supabase Postgres connection normalization

Verified on 29 November 2026:

- `DIRECT_URL` connects directly to Supabase PostgreSQL 17.12 and is used by Alembic migrations.
- `DATABASE_URL` points to the Supabase pooler. As supplied it contains `pgbouncer=true`, which psycopg 3 rejects with `ProgrammingError: invalid URI query parameter: "pgbouncer"`. The runtime settings loader removes only the `pgbouncer` query parameter before creating the SQLAlchemy engine. After normalization, the pooled URL connects successfully.
- Keep the rest of the URL unchanged, including host, port 6543, credentials and other query parameters.
- Do not log either URL. Health checks report connectivity status only.

Implementation contract:

1. `settings.runtime_database_url` = normalized `DATABASE_URL`.
2. `settings.migration_database_url` = `DIRECT_URL`.
3. FastAPI, SQLAlchemy repositories and in-process workers use `runtime_database_url`.
4. Alembic uses `migration_database_url`.
5. Tests use SQLite in-memory or temporary files unless explicitly marked as integration tests against Supabase.

