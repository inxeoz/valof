# OfferTrust flows

These are the two approved demo scenarios. Structured entry is the primary submission path. ADAPI is optional for file ingestion. Every service writes Evidence; only the decision engine sets Authenticity Status.

## Authentication

```mermaid
flowchart TD
    A[User selects Candidate or HR login] --> B[Enter email and password]
    B --> C[FastAPI calls Supabase Auth]
    C --> D{Valid?}
    D -->|No| E[Return generic login error]
    D -->|Yes| F[Issue signed HttpOnly session cookie]
    F --> G{Candidate?}
    G -->|Yes| H[Candidate dashboard]
    G -->|No| I[HR dashboard for assigned Company]
    I --> J{Authorized role?}
    J -->|No| K[Show no access]
    J -->|Yes| L[Company workspace]
```

Candidate self-registration is allowed. An HR User must be invited or approved into a Company workspace; a Company Admin controls HR roles.

## Scenario A — Enrolled Company

```mermaid
flowchart TD
    A[HR User logs in] --> B[Company profile checked against GOVAPI snapshot]
    B --> C[Company Admin authorizes HR User]
    C --> D[HR User enters structured Offer fields]
    D --> E[OfferTrust creates OfferTrust ID and issuance record]
    E --> F[Offer is sent to Candidate]
    F --> G[Candidate logs in]
    G --> H[Structured entry or ADAPI file ingestion]
    H --> I[OpenCode maps text to schema with beam-free]
    I --> J[SHA-256 and duplicate check]
    J --> K[Compare extracted fields with issuance record]
    K --> L{Required fields match?}
    L -->|Yes| M[COMPANY_CONFIRMED Evidence]
    L -->|No| N[MISMATCH_REVIEW flag]
    M --> O[Decision engine]
    N --> O
    O --> P[Authenticity Status: VERIFIED]
    P --> Q[Verification Passport]
```

## Scenario B — Non-Enrolled Company

```mermaid
flowchart TD
    A[Candidate logs in] --> B[Grant document-analysis Consent]
    B --> C[Structured entry or ADAPI file ingestion]
    C --> D[OpenCode maps fields with beam-free]
    D --> E[SHA-256 and PDF metadata checks when a file exists]
    E --> F[GOVAPI company snapshot plus DNS/RDAP/crt.sh Evidence]
    F --> G[Grant company-contact Consent]
    G --> H[Resolve independent company channel]
    H --> I[Create limited Verification Request]
    I --> J[HR User logs in at responding Company]
    J --> K{Authenticated response}
    K -->|Confirms required fields| L[COMPANY_CONFIRMED Evidence]
    K -->|Confirms some fields| M[PARTIALLY_VERIFIED]
    K -->|Denies with reliable evidence| N[Reviewer decision]
    K -->|No response| O[PENDING_VERIFICATION then UNVERIFIABLE after timeout]
    L --> P[Decision engine]
    M --> P
    N --> P
    O --> P
    P --> Q[Verification Passport]
```

## Consent-based sharing

```mermaid
sequenceDiagram
    actor HR
    participant OT as OfferTrust
    actor Candidate
    HR->>OT: Request named fields for a stated purpose
    OT->>Candidate: Show requester, fields, purpose and expiry
    Candidate->>OT: Approve or reject
    OT->>HR: Return only approved fields
    OT->>OT: Record disclosure in Audit Log
```

## Fraud report and registry

```mermaid
flowchart TD
    A[Report submitted with Evidence] --> B[REPORTED]
    B --> C[UNDER_REVIEW]
    C --> D{Evidence sufficient?}
    D -->|No| E[NOT_SUBSTANTIATED or DISMISSED]
    D -->|Yes| F[SUBSTANTIATED in restricted registry]
    F --> G[Notify affected party]
    G --> H[APPEALED]
    H --> I[Reassessment]
    I --> J[CLOSED with recorded reason]
```

The registry is never public. Similarity and LLM anomalies can open a review but cannot decide a finding.
