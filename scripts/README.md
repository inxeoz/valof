# OfferTrust HTTP integration check

`offer_trust_demo.py` exercises the two demo paths against a running backend. It
uses only the Python standard library and does not modify backend or frontend
files.

## Required accounts

Use a seeded or otherwise confirmed local database. The Candidate must already
exist because the SRD enables Supabase email confirmation. The two HR accounts
must have active memberships in different Companies. The enrolled HR membership
must have `COMPANY_ADMIN` or `ISSUER`; the non-enrolled HR membership must be
allowed to answer Verification Requests.

| Environment variable | Purpose |
| --- | --- |
| `OFFERTRUST_BASE_URL` | Backend origin; default `http://127.0.0.1:8000` |
| `OFFERTRUST_CANDIDATE_EMAIL` / `OFFERTRUST_CANDIDATE_PASSWORD` | Candidate account |
| `OFFERTRUST_ENROLLED_HR_EMAIL` / `OFFERTRUST_ENROLLED_HR_PASSWORD` | Enrolled Company issuer |
| `OFFERTRUST_NON_ENROLLED_HR_EMAIL` / `OFFERTRUST_NON_ENROLLED_HR_PASSWORD` | Company Confirmation responder |
| `OFFERTRUST_PLATFORM_ADMIN_EMAIL` / `OFFERTRUST_PLATFORM_ADMIN_PASSWORD` | Audit Log reader |
| `SEED_PASSWORD` | Fallback password for all four accounts |

Per-account email overrides are optional. The defaults match the backend seed:
`asha@example.com`, `priya@acmetech.example`, `meera@northstar.example`, and
`admin@example.com`. A per-account password overrides `SEED_PASSWORD`.

Values can be supplied in the process environment or in the selected dotenv file.
Process environment values take precedence. The script never prints credentials,
session cookies, CSRF tokens, response bodies, or Audit Log rows.

## Run

Start the migrated and seeded backend, then run:

```bash
python3 scripts/offer_trust_demo.py
```

For the backend-generated local credential file, select it explicitly:

```bash
python3 scripts/offer_trust_demo.py --env-file backend/.env.local
```

The script creates uniquely named Offers. It checks:

- readiness, login, cookie flags, generic login errors, and missing/invalid CSRF;
- enrolled issuance, Candidate matching, `VERIFIED` Passport, and issuance Evidence;
- cross-Company access denial and Candidate access to Admin data;
- compensation hiding, partial field approval, disclosure audit, and revocation;
- non-enrolled `PENDING_VERIFICATION`, rejection without active Consent,
  candidate-recorded company-contact Consent, and partial Company Confirmation;
- unanswered request expiry to `UNVERIFIABLE`, Passport wording, and timeout audit.

### Timeout fixture

The default verification window is too long for an interactive check. Start a
local test backend with a short verification window and run the script with a
matching maximum wait:

```bash
VERIFICATION_REQUEST_TTL_SECONDS=60 python3 scripts/offer_trust_demo.py \
  --timeout-wait-seconds 1800
```

The backend must implement `VERIFICATION_REQUEST_TTL_SECONDS` as a local/test
override; the SRD currently names only `VERIFICATION_REQUEST_TTL_HOURS`. The
script allows 20 minutes beyond request expiry for the documented 15-minute
scheduler; the default total wait limit is 30 minutes. If the actual window does
not fit `--timeout-wait-seconds`, the script
fails before waiting and explains how to proceed. Timeout verification is required
by default. Use `--skip-timeout` (or `OFFERTRUST_TIMEOUT_MODE=skip`) only when a
separate test already covers expiry; `--require-timeout` makes the default explicit.

Optional timing settings are `OFFERTRUST_HTTP_TIMEOUT_SECONDS`,
`OFFERTRUST_POLL_SECONDS`, and `OFFERTRUST_OFFER_WAIT_SECONDS`.

## Repository checks

```bash
make check
```

This runs backend Ruff checks and tests, frontend checks, and then the HTTP
integration check. The backend must already be running for the final step.
`make check-demo` uses `backend/.env.local` when present, otherwise `backend/.env`.
