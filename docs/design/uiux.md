# OfferTrust UI/UX plan

Status: approved UI/UX baseline. The clickable prototype is `prototype/offertrust-uiux.html`.

## Design intent

The product should feel like a precise verification workspace, not a marketing site or an AI demo. The user should always know:

1. What needs attention.
2. What action is primary.
3. What is verified, pending or unverified.
4. Which source supports each claim.

No gradients, oversized hero copy, emoji, stock illustrations, fake charts, decorative cards, sparkle icons or "AI-powered" badges.

## Visual system

- Background: warm off-white.
- Primary text: near-black.
- Secondary text: neutral gray with AA contrast.
- One accent: deep indigo for primary actions and active navigation.
- Semantic colors: green for verified, amber for pending, red for rejected, gray for unavailable.
- Status always uses text plus color, never color alone.
- 4/8/12/16/24/32 spacing scale.
- System font stack.
- Square to 8px radii; no pill-shaped cards.
- 1px borders; no default drop shadows.
- Shadows only for menus, dialogs and sticky action bars.
- Motion only for progress and state changes; no entrance animation on every component.

## Information hierarchy

Every page follows this order:

1. Page title and role/context.
2. Primary action or current blocker.
3. Current state summary.
4. Detailed evidence or records.
5. Secondary metadata and history.

Offer cards are not the default. Offers, Evidence and requests use compact rows and tables because users compare fields and statuses.

## Required screens

### Candidate

1. **Login / register**
2. **Dashboard**
3. **Submit Offer**
4. **Offer detail / Verification Passport**
5. **Consent inbox**
6. **Fraud report / appeal**

### HR

1. **Login**
2. **Company dashboard**
3. **Issue Offer**
4. **Incoming verification request**
5. **Consent request**

### Reviewer / Admin

1. **Review queue**
2. **Case decision**
3. **Audit log**

## Candidate dashboard

The dashboard is a work queue, not a set of KPI tiles.

```text
OfferTrust                                    Candidate · Asha R.       [Sign out]
[Offers] [Consents] [Reports]                                 [ + Submit offer ]

Offers
Filter: All statuses v                         Search company or offer ID

STATUS          COMPANY / ROLE                 SUBMITTED       NEXT ACTION
Verified        Acme · Software Engineer       29 Nov          View passport
Pending         Northstar · Product Analyst    29 Nov          Awaiting company
Needs action     Delta · UX Designer           28 Nov          Review consent
Unverifiable    Orbit · Data Engineer          27 Nov          View Evidence

Right rail when width allows:
Needs your action
- Approve CTC sharing for Delta
- Correct candidate name for Orbit
```

The only large primary button is `Submit offer`. Status rows show the next action in plain language.

## Submit Offer

The page uses two paths with equal clarity: `Enter details` and `Upload document`. Structured entry is the recommended path.

```text
Submit offer
Enter details first. Upload only if you want document ingestion.

[ Enter details ]  [ Upload document ]

Company
Legal name *                         CIN
Website                             GSTIN

Role
Job title *                         Department
Employment type                     Work mode

Compensation
Currency *       CTC         Fixed pay      Variable pay
Joining bonus    Other components

Dates
Issue date *     Acceptance deadline       Joining date

[ Review submission ]   [ Cancel ]
```

If a file is uploaded, show ADAPI credit cost before extraction and show a field-level review step. Never hide a low-confidence or missing field.

## Verification Passport

The Passport is the core screen. It must explain the result without making the user decode a score.

```text
Acme Technologies · Software Engineer
Authenticity: VERIFIED        Lifecycle: OFFERED        Processing: COMPLETED

What is verified
Company identity     CIN and legal name matched GOVAPI snapshot
Offer issuance       Matched official issuance record
Candidate match      Candidate profile matches issuance record
Compensation         CTC and fixed pay match issuance record

What is not verified
GST registration    Not checked
Document signature  No digital signature found

Evidence
FIELD             SUBMITTED VALUE       RESULT       SOURCE / TIME
CIN               U72900...              Passed       GOVAPI snapshot
Offer ID          OT-2026-000001         Passed       Issuance record
CTC               INR 12,00,000          Passed       Issuance record
GSTIN             —                     Not checked  Company confirmation

[ Share selected fields ]  [ Report issue ]
```

`Verified` never means every possible field was checked. The Passport separates confirmed, unconfirmed and unavailable facts.

## Consent inbox

Requests use rows, not notification cards.

```text
Consent requests

HR USER / COMPANY          FIELDS REQUESTED             EXPIRES       ACTION
Rahul · Acme               Company, CTC                 2 days        Review
Meera · Northstar          Offer exists                 7 days        Review

Review request
Purpose: compensation comparison
Fields: [x] Company name  [x] CTC  [ ] Fixed pay
Expiry: 2 days
[ Deny ]  [ Approve selected fields ]
```

## HR dashboard

The HR dashboard starts with work that only HR can do.

```text
Acme Technologies                         HR · Priya       [Sign out]
[Issue offer] [Verification requests] [Company offers]

Incoming verification requests
CANDIDATE / ROLE                 REQUESTED FIELDS          EXPIRES       ACTION
Asha R. · Software Engineer      Candidate, role, CTC       3 days        Review
Karan · Data Analyst            Candidate, role            5 days        Review

Company offers
STATUS          CANDIDATE / ROLE                 ISSUED         ACTION
Verified        Asha R. · Software Engineer       29 Nov          View
Pending         Karan · Data Analyst            28 Nov          View
```

HR never gets a global Candidate search or access to another Company's data.

## Issue Offer

The form mirrors Candidate submission fields so matching is understandable. Before submission, HR sees a confirmation preview and the exact fields that will become the official issuance record.

After issuance, show the OfferTrust ID and a clear next step: share the verification link or invite the Candidate.

## Verification request response

The response screen shows only the fields needed to decide.

```text
Verify offer for Asha R.

Offer ID       OT-2026-000001
Role           Software Engineer
Company        Acme Technologies
Issue date     29 Nov 2026

Confirm each field:
[x] Candidate name matches
[x] Role matches
[ ] CTC matches
[ ] Joining date matches

Response: Confirm selected fields
Reason is required for denial or mismatch.

[ Submit response ]
```

Compensation is hidden by default unless the Candidate granted sharing Consent.

## Reviewer queue

Reviewers see conflicts and Evidence side by side. The decision panel requires a reason and keeps the original Offer visible.

No reviewer screen exposes a "fraud score" as the main decision surface.

## Responsive behavior

- Desktop: left rail for navigation when a workspace has more than four sections; otherwise top navigation.
- Tablet: collapse the rail to icons with labels on focus.
- Mobile: top bar, stacked offer rows and a fixed primary action at the bottom.
- Tables become stacked field rows; never require horizontal scrolling.
- Evidence details open in a drawer on desktop and a full-screen sheet on mobile.

## Accessibility

- AA contrast minimum.
- Visible keyboard focus.
- Labels above inputs; errors below inputs.
- Status badges include text.
- Async updates use polite live regions.
- Dialogs trap focus and return focus to the trigger.
- Every action is reachable without a pointer.
- Missing data is shown as `Not available`, not hidden.

## Required states

Each data screen needs: loading, empty, error, partial data, pending external check and unavailable source. Empty states explain the next action and contain one primary button.

## Anti-slop checklist

- No gradient hero.
- No emoji or sparkle icons.
- No generic "Welcome back" dashboard filler.
- No metric cards without a decision or action.
- No marketing copy inside operational screens.
- No fake analytics charts before real data exists.
- No excessive rounded cards.
- No animation that delays reading or action.
- No AI badge or confidence percentage presented as truth.

## UI acceptance criteria

- Candidate can submit an Offer and understand its Passport in under two minutes.
- HR can issue an Offer and respond to a verification request without training.
- Every status has a plain-language explanation.
- Every verification field has a source, time and limitation.
- Consent is explicit and field-level.
- No confidential value appears without authorization.
- Mobile supports the complete Candidate journey.
- Keyboard-only completion is possible for login, submission and consent.
