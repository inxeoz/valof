# OfferTrust design baseline

OfferTrust verifies recruitment offers and lets Candidates control who sees verified compensation. This pack is the approved design baseline for the hackathon build. Application code starts only after this pack is reviewed.

## Product boundary

Build one working vertical slice with two demo paths:

1. Enrolled Company: HR User issues an Offer, Candidate submits it, the platform matches the official issuance record, and the result is `VERIFIED`.
2. Non-Enrolled Company: Candidate submits an Offer, public and document Evidence is collected, Company Confirmation is requested, and the result stays `PENDING_VERIFICATION` until reliable evidence arrives.

Resume parsing, blockchain, custom fraud ML, ATS integrations, broad scraping, automatic blacklisting and business-model logic are out of scope.

## Actors and access

- **Candidate**: self-registers, submits Offers, reviews Evidence, controls Consent and Lifecycle actions.
- **HR User**: belongs to one Company, issues or confirms Offers, sees only that Company's data.
- **Company Admin**: verifies Company details and manages HR User authorization.
- **Reviewer**: investigates conflicts and Fraud Reports, records reasons and handles appeals.
- **Platform Admin**: manages access and reads Audit Logs.

Company and Candidate data are tenant-isolated on the server.

## Approved stack

| Area | Choice |
| --- | --- |
| Frontend | React + TypeScript + Vite + Tailwind + shadcn/ui |
| Workflow state | XState for upload, verification request, Consent and appeal |
| Backend | FastAPI + Pydantic + SQLAlchemy + Alembic |
| Database | Supabase Postgres for deployment when `DATABASE_URL` is configured; SQLite for local fallback |
| Document storage | Supabase Storage for deployment when bucket settings are configured; private local store for local fallback |
| Auth | Supabase Auth for identity; FastAPI issues signed HttpOnly app cookies |
| Company identity | GOVAPI querying the data.gov.in company-master snapshot |
| Document ingestion | ADAPI through the Adaption SDK; no in-house OCR |
| LLM | `beam-free` first, `gpt-5-nano` fallback on 403/429 through `https://opencode.ai/inference/openai/v1` |
| Domain Evidence | `crt.sh`, DNS and RDAP |
| Verification | Own deterministic decision engine plus authorized human review |

Supabase Auth is required. Supabase Postgres and Storage are the deployment targets once their connection and bucket settings are provided. Mistral OCR, OpenAI direct, Surepass, Inngest, Resend, Sentry and Vercel/Render are not required.

## Service boundaries

- Auth service owns users, roles, password hashes and sessions.
- Offer service owns Offer, Lifecycle, versions and issuance records.
- Ingestion service owns structured entry, ADAPI ingestion and extraction provenance.
- Evidence service owns company snapshot checks, domain checks, document checks and LLM anomalies.
- Decision engine is the only service that sets Authenticity Status.
- Consent service owns sharing permissions and access disclosure.
- Fraud service owns reports, investigations, findings and appeals.
- Audit service records consequential actions.

## Security baseline

- Supabase Auth owns passwords. OfferTrust stores no password hashes.
- Sessions use short-lived signed JWTs in HttpOnly cookies with CSRF protection.
- Every API enforces role and Company/Candidate ownership.
- Private files have random storage keys and download only through authorized endpoints.
- Secrets stay in `.env` and are never returned by the API.
- External calls run server-side with timeouts, bounded retries and caching.
- Compensation is hidden from HR until a Consent grant exists.
- Audit records cover status changes, confirmation responses and compensation disclosure.

## Credentials

`.env` contains `GOVAPI`, `ADAPI` and `OPENCODEAPI`. GOVAPI is sent as the `api-key` query parameter. ADAPI is sent as `Authorization: Bearer <ADAPI>`. OPENCODEAPI is sent as `Authorization: Bearer <OPENCODEAPI>`. Keys are never exposed to the frontend.
