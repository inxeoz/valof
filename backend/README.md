# OfferTrust backend

## Run locally

From the repository root, keep the supplied `backend/.env` file. The backend loads it automatically; values in `backend/.env.local` override it.

```bash
cd backend
uv venv
uv pip install -e '.[dev]'
alembic upgrade head
python -m app.core.seed
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Set `DOCS_ENABLED=true` in the local backend environment to expose `/docs`, `/redoc`, and `/openapi.json`. They are disabled by default. `GET /healthz` and `GET /readyz` need no login.

## Demo accounts

`python -m app.core.seed` creates confirmed Supabase Auth users and local profiles for:

- Candidate: `asha@example.com`
- Company Admin / HR: `priya@acmetech.example`
- Non-enrolled Company HR: `meera@northstar.example`
- Reviewer: `reviewer@example.com`
- Admin: `admin@example.com`

Set `SEED_PASSWORD` for all seeded accounts, or set each `OFFERTRUST_*_PASSWORD` value used by `scripts/offer_trust_demo.py`. There is no default password. Existing users are not reset.

The requested local Admin is confirmed and can sign in. Its generated password is stored only in ignored `backend/.env.admin.local` under `OFFERTRUST_REQUESTED_ADMIN_PASSWORD`. Never print, commit, or share that value.

## Configuration assumptions

- `APP_JWT_SECRET` signs the OfferTrust session cookie. `JWT_SECRET` is accepted as a compatibility fallback for older environment examples.
- `DATABASE_URL` is normalized by removing only `pgbouncer=true`. Alembic uses `DIRECT_URL`.
- `SUPABASE_STORAGE_BUCKET` is optional in this build. Uploaded files and raw evidence stay in private local directories with `0700` directories and `0600` files.
- External integration keys are optional at runtime. A failed source becomes Evidence with an `UNAVAILABLE` result and never proves or rejects an Offer.
- `GOVAPI_DATASET_ID` must be set to the chosen data.gov.in company-master resource ID before live GOVAPI matching can return a company record.

## Disposable local demo environment

`backend/.env.local` is ignored by Git and loaded after `backend/.env`. Use it for generated local-only credentials. Do not commit it or print its values.

Generate local-only values without printing them. The command keeps values that are already present:

```bash
cd backend
python - <<'PY'
from pathlib import Path
import secrets

path = Path('.env.local')
lines = path.read_text().splitlines() if path.exists() else []
current = dict(line.split('=', 1) for line in lines if '=' in line)
for key, length in (('APP_JWT_SECRET', 48), ('SEED_PASSWORD', 24)):
    current.setdefault(key, secrets.token_urlsafe(length))
path.write_text('\n'.join(f'{key}={value}' for key, value in current.items()) + '\n')
path.chmod(0o600)
PY
```

The seed command and uvicorn load the file automatically:

```bash
cd backend
alembic upgrade head
python -m app.core.seed
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The end-to-end runner can read the same ignored file:

```bash
python scripts/offer_trust_demo.py --env-file backend/.env.local
```

For a timeout test, set `VERIFICATION_REQUEST_TTL_SECONDS=60` in `backend/.env.local` and restart uvicorn. When this override is present, the in-process expiry scheduler polls every 15 seconds. Without the override, the SRD default remains 72 hours and the scheduler runs every 15 minutes. Allow one scheduler interval plus polling time for the expired request to become `UNVERIFIABLE`.

```bash
python scripts/offer_trust_demo.py --env-file backend/.env.local --timeout-wait-seconds 1800
```

The SRD names five planned migrations. This build uses four chained revisions (two initial, one contract, one notification); together they create the full schema and later notification and review columns. No schema features are omitted. The single head is `b6f1a4c0e923`.

## In-app notifications

`GET /api/v1/notifications` returns the authenticated user's notification inbox; `PATCH /api/v1/notifications/{id}/read` with `{"read": true|false}` changes only that user's read state. Links are app-relative paths under the recipient's role workspace. Notification bodies never contain compensation, tokens, document content or reviewer notes.

Triggers write at most one row per recipient per domain event: offer submission, evidence and verification changes, verification request creation and answer, Consent request and decision events, lifecycle changes including expiry, fraud report state changes, findings, appeals and review decisions. The internal `(user_id, event_key)` unique constraint makes retries safe, and every created notification has a `NOTIFICATION_CREATED` audit entry. The full contract is in `docs/design/notifications-and-consent-api.md`.

## Document-analysis Consent

`POST /api/v1/consents/document-analysis` with `{"expires_at": "ISO-8601 with timezone"}` creates an approved, offer-less `DOCUMENT_ANALYSIS` Consent for the Candidate. It requires the session and CSRF token, audits `CONSENT_APPROVED`, and returns `consent_id`, `id`, `state` and `expires_at`. Use either the returned `id` or display `consent_id` for the upload quote and ingest calls; the frontend uses `consent_id`. This is a self-service Consent; it never creates a company-contact or compensation-sharing request.

## Admin dashboard

Sign in as an Admin at `http://localhost:5173/admin` to create confirmed HR,
Reviewer or Admin accounts, create Companies, assign membership roles, activate
or deactivate users, inspect Company membership counts, open the review queue,
and monitor the Audit Log. Admin-created HR users can be assigned directly to a
Company as `COMPANY_ADMIN`, `ISSUER` or `VERIFIER`.

The dashboard uses `GET /api/v1/companies` for searchable Company monitoring and
the filtered `GET /api/v1/admin/users` list. Every account and membership change
requires an Admin session plus CSRF token and is audited.

## Checks

```bash
cd backend
ruff check app tests
pytest -q
```
