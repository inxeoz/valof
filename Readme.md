----

Codex Monarch Community | PromptWars 2026 codexmonarch.me
CODEX MONARCH COMMUNITY
PromptWars 2026 – Community Hackathon | 29 November 2026
Problem Statement: OfferTrust
A Transparent and Verified Recruitment Offer Portal
Challenge
Build a secure platform where candidates, HR professionals, and companies can upload, verify, and access recruitment offer
information. The solution must detect fake or duplicate offer letters, enable consent-based sharing of verified compensation
details, and maintain a transparent, accountable ecosystem through fraud reporting and a blacklist mechanism backed by
verified evidence.
Background
Candidates often receive multiple job offers, while HR professionals find it hard to verify whether an existing offer is genuine.
There is no centralized platform to verify offer letters or compare verified compensation, which leads to fake offer letters,
incorrect salary claims, misleading information and confusion during recruitment and placements.
What the Platform Should Enable
• Students can view verified offers released by participating companies and HR professionals.
• HR professionals can check whether a candidate holds another offer and view its verified compensation, subject to
candidate consent.
• Companies can maintain authentic records of the offers they issue.
• Fake offer letters and misleading recruitment information can be identified and prevented.
• A blacklist mechanism can flag candidates, HR professionals or companies involved in verified fraud.
Key Features
Module Requirements
Candidate Portal Registration and profile; upload offer letters; view verified offers (company, role, CTC, fixed,
variable, status); track status (Offered, Accepted, Declined, Withdrawn, Joined); control what
HR can see; notifications on verification or updates.
HR and Company Portal Organization verification; issue official offer letters; verify candidate-submitted letters; check if a
candidate holds another offer; view authorized compensation details; track and update offer
status.
Offer Verification System Document authenticity and HR/company identity verification; unique offer ID; duplicate offer
detection; statuses (Verified, Pending Verification, Rejected, Expired); digital audit trail.
Transparency Dashboard Verified offers by company and role; compensation comparison for candidates; dashboard for
placement coordinators and admins; no public exposure of confidential data.
Blacklist and Fraud
Reporting
Report fake or misleading offers; investigation and review before blacklisting; appeals and
explanations; records of decisions and reasons.
Expected Solution
A functional web or mobile application demonstrating the complete offer verification workflow, including: secure authentication
and role-based access; candidate, HR, company and administrator dashboards; offer-letter upload and verification; verified
offer tracking and transparency features; fraud reporting and blacklist management; secure storage of sensitive documents;
and a simple, user-friendly interface.
Innovation Opportunities (Optional)
AI-based offer-letter fraud detection; OCR extraction of salary and company details; digital signatures and document
verification; blockchain-based immutable verification records; automated duplicate offer detection; recruitment trends and
compensation analytics.
Expected Impact
Build trust between candidates and recruiters; reduce fake offer letters and recruitment fraud; improve transparency in campus
placements; help HR professionals make informed hiring decisions; enable candidates to make better career choices; establish
a reliable and accountable recruitment ecosystem.
Judging Criteria
Problem understanding and idea; functionality and working implementation; use of AI tools and technology stack; features and
innovation; overall implementation and execution.
Final Challenge
Can you build a secure and transparent recruitment platform where every offer is verifiable, every stakeholder is accountable,
and trust becomes the foundation of hiring?
Note: Submission deadline: 5:00 PM, 29 November 2026 (Hack2Skill). Keep your GitHub repository and project link ready.

---

# OfferTrust implementation

The approved product specification is in `docs/design/`. The runnable backend is
in `backend/`, the web application is in `frontend/`, and the live demo check is
in `scripts/offer_trust_demo.py`.

## Prerequisites

- Python 3.11+ and `uv`
- Node.js 20+ and npm
- Supabase and database credentials in the ignored `backend/.env` file
- A deployment-provided `APP_JWT_SECRET` and `SEED_PASSWORD` for local demo users

Do not commit `backend/.env`, `backend/.env.local`, `frontend/.env`, databases, uploaded documents, or
raw evidence. Seeded accounts must be confirmed because Supabase email
confirmation is enabled.

## Run locally

```bash
# Backend
cd backend
uv venv
uv pip install -e '.[dev]'
alembic upgrade head
python -m app.core.seed
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

In a second terminal:

```bash
cd frontend
cp .env.example .env
# Set CONFIG_BACKENDURL in .env to the backend origin.
npm install
npm run dev
```

Open `http://localhost:5173`. See `backend/README.md`, `frontend/README.md`, and
`scripts/README.md` for configuration details and the disposable local
credential-file workflow. The implementation includes field-level Consent, a
Verification Passport, restricted fraud review, an Audit Log, and in-app
notifications for all roles.

## Checks

```bash
make check-backend
make check-frontend
```

With the migrated, seeded backend running:

```bash
python3 scripts/offer_trust_demo.py --env-file backend/.env.local
```

The default verification window is 72 hours. To exercise real timeout behavior,
start a local test backend with `VERIFICATION_REQUEST_TTL_SECONDS=15`; the
15-minute scheduler can then take up to 15 minutes to expire the request.
Browser tests are documented in `frontend/README.md`.

----
