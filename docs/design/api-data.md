# OfferTrust API and data sketch

FastAPI exposes the contract. SQLAlchemy stores data in Supabase Postgres when deployed and SQLite as a local fallback. Supabase Storage holds deployed documents; the local fallback uses a private directory. External API calls stay server-side.

## Authentication and access

| Method | Endpoint | Purpose |
| --- | --- | --- |
| POST | /api/v1/auth/register/candidate | Self-register a Candidate |
| POST | /api/v1/auth/login | Candidate or HR login |
| POST | /api/v1/auth/logout | Clear the session cookie |
| GET | /api/v1/auth/me | Read current user and roles |
| POST | /api/v1/companies | Register a Company profile |
| POST | /api/v1/companies/{id}/members | Invite or approve an HR User |
| PATCH | /api/v1/companies/{id}/members/{user_id} | Set HR role or revoke access |

Login returns a signed HttpOnly cookie, not a token in local storage. All mutating cookie-authenticated requests require a CSRF token.

## Candidate and Offer endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| POST | /api/v1/offers/structured | Submit structured Offer fields |
| POST | /api/v1/offers/ingest | Upload a document for ADAPI ingestion |
| GET | /api/v1/offers | List the current Candidate's Offers |
| GET | /api/v1/offers/{offer_id} | Read an owned Offer |
| GET | /api/v1/offers/{offer_id}/verification | Read Verification Passport |
| POST | /api/v1/offers/{offer_id}/consents | Record or revoke Consent |
| POST | /api/v1/offers/{offer_id}/verification-request | Start Company Confirmation |
| POST | /api/v1/offers/{offer_id}/lifecycle | Record an authorized Lifecycle event |
| POST | /api/v1/offers/{offer_id}/fraud-report | Submit a Fraud Report |

## HR and confirmation endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| POST | /api/v1/companies/{id}/offers | Issue an Offer and create an OfferTrust ID |
| GET | /api/v1/companies/{id}/offers | List that Company's issued Offers |
| GET | /api/v1/verification-requests | List requests for the current HR User's Company |
| POST | /api/v1/verification-requests/{id}/respond | Confirm, deny, partially confirm or decline |
| POST | /api/v1/companies/{id}/offers/{offer_id}/versions | Create a revised issuance record |

## Reviewer and admin endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | /api/v1/reviews | List cases requiring human review |
| POST | /api/v1/reviews/{id}/decision | Record a reviewer decision and reason |
| GET | /api/v1/fraud-cases | List authorized cases |
| POST | /api/v1/fraud-cases/{id}/appeal | Record an appeal |
| POST | /api/v1/fraud-cases/{id}/decision | Record finding or appeal outcome |
| GET | /api/v1/admin/audit-logs | Read Audit Logs with authorization |

Internal ingestion, Evidence and decision steps run behind these endpoints. They write checks and Evidence before any status changes.

## Access rules

- Candidate endpoints require ownership of the Offer.
- HR endpoints require an active membership in the requested Company.
- Company A HR Users cannot read Company B data.
- Reviewers cannot read data outside assigned cases.
- Candidate-facing responses never include internal reviewer notes or another Candidate's data.
- Compensation disclosure requires an active Consent grant and is logged.
