# Canonical status model

OfferTrust uses three separate status axes: Authenticity Status, Lifecycle Status and Processing Status. `Suspicious` is a Review Flag, not a status, and `EXPIRED` belongs to Lifecycle Status only.

The source documents and problem statement use overlapping words such as Verified, Pending, Rejected, Expired, Suspicious and Inconclusive. One field cannot represent those facts without hiding whether an Offer is genuine, where it stands commercially or whether processing finished. This trade-off adds fields to the data model but prevents contradictory UI states and preserves the core rule that a genuine offer can expire without becoming fraudulent.
