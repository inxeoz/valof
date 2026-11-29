# In-app notifications and document-analysis Consent API

## In-app notifications

SRS FR-099 to FR-104 are implemented in-app only; no email or SMS is sent.

- `GET /api/v1/notifications` returns `{items, total, limit, offset}`. Each item has `id`, `title`, `body`, `link`, `event_type`, `subject_id`, `read` and `created_at`. Rows are scoped to the authenticated user and ordered newest first.
- `PATCH /api/v1/notifications/{notification_id}/read` accepts `{"read": true|false}` and requires session plus CSRF. The owning user can set either state. Read state never changes the source event or Audit Log.
- `link` is an app-relative path under the recipient's role workspace: `/candidate/*`, `/hr/*`, `/reviewer/*` or `/admin/audit`. Backend never returns another role's prefix or another tenant's id.
- The body contains no compensation value, password, token, private document content or internal reviewer note.
- The internal `event_key` is unique with `(user_id, event_key)`. It is derived from a domain event, audit, job, consent, case, request or offer-version id, never a timestamp, and is not returned by the API. `notify()` inserts on conflict-do-nothing, so a retried trigger creates at most one row per recipient per event. Each created row emits an `NOTIFICATION_CREATED` audit entry.
- Triggers: offer submission, evidence/status change, verification outcome, verification request received/answered, Consent request/decision/revocation, lifecycle change (including expiry), fraud report state change, registry finding, appeal state change and review decision.

## Document-analysis Consent

- `POST /api/v1/consents/document-analysis` requires a Candidate session and CSRF token. Body: `{"expires_at": "ISO-8601 with timezone"}`, which must be in the future.
- The endpoint creates a directly `APPROVED` Consent with purpose `DOCUMENT_ANALYSIS`, `offer_id = null`, requester and candidate set to the caller, and audits `CONSENT_APPROVED`. It returns `{consent_id, id, state, expires_at}`.
- The candidate can use either the returned `id` or display `consent_id` for `POST /api/v1/offers/ingest/quote` and `POST /api/v1/offers/ingest`. The frontend uses `consent_id`. It never creates a company-contact or compensation-sharing request.
- Alembic revision `b6f1a4c0e923` (after `e7b4c1a9d620`) creates the notifications table, the `(user_id, event_key)` unique constraint, the user/created index and makes `consents.offer_id` nullable.
