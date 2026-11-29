# Demo and decision scenarios

## Scenario A — Enrolled Company

1. Company Admin registers a Company and approves an HR User.
2. GOVAPI returns the Company snapshot; the result is recorded as Company Identity Evidence.
3. HR User issues an Offer through structured entry.
4. OfferTrust creates an OfferTrust ID and official issuance record.
5. Candidate logs in and submits the same Offer through structured entry or ADAPI.
6. Extracted fields match the issuance record.
7. Decision engine sets `VERIFIED`; Lifecycle remains `OFFERED`.
8. Candidate approves a field-level sharing request for CTC.
9. HR sees only approved fields; the disclosure is logged.

## Scenario B — Non-Enrolled Company

1. Candidate self-registers, logs in and submits an Offer.
2. GOVAPI, DNS, RDAP and crt.sh produce Evidence with source dates and limitations.
3. Candidate grants company-contact Consent.
4. OfferTrust creates a Verification Request through an independently identified channel.
5. Before response, Authenticity Status is `PENDING_VERIFICATION`.
6. HR User logs in and can confirm, partially confirm, deny or say unable to verify.
7. No response ends in `UNVERIFIABLE` after the configured timeout, never automatic rejection.

## Decision fixtures

| Fixture | Expected Authenticity Status |
| --- | --- |
| Authenticated issuance record matches required fields | `VERIFIED` |
| Issuance record matches but uploaded candidate differs | `PENDING_VERIFICATION` plus review flag |
| Authenticated confirmation confirms required fields | `VERIFIED` |
| Confirmation confirms Offer but withholds compensation | `PARTIALLY_VERIFIED` |
| Authenticated denial awaits review | `PENDING_VERIFICATION` plus review flag |
| Reviewer records reliable denial finding | `REJECTED` |
| No response after timeout | `UNVERIFIABLE` |
| crt.sh timeout or no records | No fraud verdict |
| Same Offer ID across Candidates | Review flag, not automatic blacklist |
| Verified Offer later expires | Lifecycle `EXPIRED`, Authenticity stays `VERIFIED` |
| Verified Offer later withdrawn | Lifecycle `WITHDRAWN`, Authenticity history preserved |

## Acceptance checks

- Candidate and HR login work with role separation.
- Company A HR cannot read Company B data.
- Candidate cannot read another Candidate's Offer.
- Compensation is hidden without Consent.
- Every consequential status and disclosure is audited.
- External service failure does not create a fraud verdict.
- ADAPI failure does not block structured entry.
