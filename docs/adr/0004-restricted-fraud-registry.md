# Restricted fraud registry instead of a public blacklist

Fraud findings live in a restricted Evidence-Backed Fraud Intelligence Registry. A report starts an investigation; only an authorized reviewer can substantiate a finding, and every finding carries evidence, reasons, notification and an appeal path. Similarity and AI anomaly output can open a review but cannot blacklist anyone.

The problem statement asks for a blacklist, but the design docs warn that public or automatic blacklisting would damage people on unverified evidence. We chose the restricted registry because it satisfies accountability while keeping consequential decisions reviewable. This is hard to reverse because report workflows, access rules and retention depend on it.
