# OfferTrust frontend

React, TypeScript, Vite, React Query, XState and Tailwind CSS.

## Local run

From the repository root, configure `.env` and start the backend. Then configure the frontend backend URL:

```bash
cd frontend
cp .env.example .env.local
# Set BACKENDURL in .env.local, for example:
# BACKENDURL=http://127.0.0.1:8000
npm install
npm run dev
```

Open `http://localhost:5173`. In local development, `BACKENDURL` sets the Vite proxy target for `/api`, `/healthz` and `/readyz`. Use an origin only; do not append `/api/v1`.

For a built deployment, set `VITE_BACKEND_URL` to the backend origin and rebuild the frontend. Leave it empty to use same-origin `/api/v1` requests behind a reverse proxy. Direct cross-origin use requires the frontend origin in backend `CORS_ORIGINS`; cross-site cookies also require `COOKIE_SECURE=true` and `COOKIE_SAMESITE=none`.

Vite reads environment values at startup. Rebuild production assets after changing `VITE_BACKEND_URL`.

The app uses the backend login flow. The browser keeps the `ot_session` cookie and sends the CSRF token on every mutation. No Supabase password or token is handled by this frontend.

Vite exposes only `VITE_BACKEND_URL` from the root `.env`; other `VITE_*` values are not injected by the project config. Backend secrets are never included in the browser bundle.

## Checks

```bash
npm run typecheck
npm run lint
npm run test
npm run test:e2e
npm run build
```

`npm run test:all` runs typecheck, lint, unit tests and the production build. Playwright needs its Chromium browser installed once with `npx playwright install chromium`.

The live demo tests read the ignored root `.env` and `backend/.env.local`. Set `OFFERTRUST_CANDIDATE_PASSWORD` or `SEED_PASSWORD` for the Candidate test, and `OFFERTRUST_ENROLLED_HR_PASSWORD` or `SEED_PASSWORD` for the HR test. Live tests do not enable traces or screenshots, so credentials are not retained in Playwright artifacts.

## Workspaces

- Candidate: offers, structured submission, explicit document-analysis Consent, quoted document ingestion, field review, Verification Passport, Consent decisions, reports, notifications and own Audit Log.
- HR: company dashboard, official issuance, verification responses and active Consent grants.
- Reviewer: Review Flags, Offer Evidence, fraud cases and reasoned decisions.
- Admin: onboarding and user/Company/membership management dashboard, real platform counts, review queue and Audit Log.
- All roles: in-app notification inbox with unread count, filters, read/unread state and role-authorized subject links.

The backend remains the authorization authority. Route guards only prevent accidental navigation into another role's workspace.
