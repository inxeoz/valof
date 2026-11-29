# OfferTrust

OfferTrust verifies recruitment offers and lets candidates control who sees verified compensation information. This glossary defines the domain language used in the design and avoids implementation terms.

## Language

**Offer**:
A recruitment offer issued by a company to a candidate, with terms such as role, compensation, dates and status.
_Avoid_: Job application, resume, candidacy

**Offer Letter**:
The document that states the terms of an Offer. OfferTrust verifies the Offer, not the document alone.
_Avoid_: Resume, CV, document, PDF

**Candidate**:
A person who receives or claims an Offer and controls consent for sharing information about it.
_Avoid_: Applicant, student, user

**HR User**:
A person authorized by a Company to issue or confirm Offers.
_Avoid_: Recruiter, employee, signatory

**Company**:
The organization that issues an Offer.
_Avoid_: Employer, organization, firm

**Enrolled Company**:
A Company that has an authenticated OfferTrust account and maintains official issuance records.
_Avoid_: Verified company, participating company

**Non-Enrolled Company**:
A Company without an OfferTrust account whose offer is checked through external confirmation.
_Avoid_: Unknown company, third-party company

**Company Confirmation**:
A response from an authenticated Company representative that confirms or denies specified Offer details.
_Avoid_: Verification, approval, attestation

**Authenticity Status**:
The decision about whether an Offer is backed by required issuance evidence. It is separate from lifecycle.
_Avoid_: Status, verification result, fraud score

**Lifecycle Status**:
The stage of an Offer, such as offered, accepted, declined, withdrawn, joined or expired.
_Avoid_: Status, authenticity status

**Verification Passport**:
The field-level report that shows what OfferTrust established, what remains unconfirmed and the evidence sources.
_Avoid_: Certificate, badge, score

**Evidence**:
A recorded observation with a source, time and explanation that supports a verification check.
_Avoid_: Proof, score, signal

**Consent**:
The Candidate's permission for a specific purpose, field set and time window.
_Avoid_: Agreement, permission, access

**Verification Request**:
A limited ask for Company Confirmation about named Offer fields, sent only after the Candidate grants company-contact Consent.
_Avoid_: Verification, confirmation request, query

**Review Flag**:
A recorded indicator that a human reviewer should inspect an Offer. It does not change Authenticity Status.
_Avoid_: Suspicious status, risk score, verdict

**Fraud Report**:
An allegation of misleading or fake recruitment information submitted with Evidence for review.
_Avoid_: Complaint, accusation, finding

**Fraud Registry**:
The restricted record of substantiated fraud findings, reasons, Evidence and appeal history.
_Avoid_: Blacklist, watchlist, public list

**Audit Log**:
The record of consequential actions, including status changes and compensation disclosure.
_Avoid_: Log, history, trace

**Structured Entry**:
The direct submission of Offer fields in a form, without reading an Offer Letter.
_Avoid_: Upload, OCR, extraction

**Document Ingestion**:
The processing of an uploaded document into content that can be mapped to Offer fields.
_Avoid_: Verification, offer issuance

**Company Snapshot**:
A dated public company record used as supporting Company Identity Evidence.
_Avoid_: Live registry, official issuance record
