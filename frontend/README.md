# OfferTrust frontend

React, TypeScript, Vite, React Query, XState and Tailwind CSS.

## Local run

From the repository root, configure `backend/.env` and start the backend. Then configure the frontend backend URL:

```bash
cd frontend
cp .env.example .env
# Set CONFIG_BACKENDURL in .env, for example:
# CONFIG_BACKENDURL=http://127.0.0.1:8000
npm install
npm run dev
```

Open `http://localhost:5173`. In local development, `CONFIG_BACKENDURL` sets the Vite proxy target for `/api`, `/healthz` and `/readyz`. Use an origin only; do not append `/api/v1`.

The browser always calls same-origin `/api/v1`. For deployment, set the private `CONFIG_BACKENDURL` value in your platform's Config section. The included Vercel Edge proxy at `api/[...path].ts` reads it server-side and forwards `/api/*` to the backend. Do not add a `VITE_` prefix: Vite exposes those values in the browser bundle.

If you deploy through a different reverse proxy, configure it to forward `/api/*` to `CONFIG_BACKENDURL` instead. Vite reads config values at startup; restart the dev server after changing `CONFIG_BACKENDURL`.

The app uses the backend login flow. The browser keeps the `ot_session` cookie and sends the CSRF token on every mutation. No Supabase password or token is handled by this frontend.

The frontend bundle contains no backend origin. `CONFIG_BACKENDURL` is read only by local Vite config and the deployed Edge proxy.

## Checks

```bash
npm run typecheck
npm run lint
npm run test
npm run test:e2e
npm run build
```

`npm run test:all` runs typecheck, lint, unit tests and the production build. Playwright needs its Chromium browser installed once with `npx playwright install chromium`.

The live demo tests read `backend/.env` and `backend/.env.local`. Set `OFFERTRUST_CANDIDATE_PASSWORD` or `SEED_PASSWORD` for the Candidate test, and `OFFERTRUST_ENROLLED_HR_PASSWORD` or `SEED_PASSWORD` for the HR test. Live tests do not enable traces or screenshots, so credentials are not retained in Playwright artifacts.

## Workspaces

- Candidate: offers, structured submission, explicit document-analysis Consent, quoted document ingestion, field review, Verification Passport, Consent decisions, reports, notifications and own Audit Log.
- HR: company dashboard, official issuance, verification responses and active Consent grants.
- Reviewer: Review Flags, Offer Evidence, fraud cases and reasoned decisions.
- Admin: onboarding and user/Company/membership management dashboard, real platform counts, review queue and Audit Log.
- All roles: in-app notification inbox with unread count, filters, read/unread state and role-authorized subject links.

The backend remains the authorization authority. Route guards only prevent accidental navigation into another role's workspace.
