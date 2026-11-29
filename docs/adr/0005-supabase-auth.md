# Supabase Auth for identity

Supabase Auth owns user identity, password storage, confirmation and reset. OfferTrust stores the Supabase user ID, app roles and Company/Candidate ownership, then issues its own short-lived app JWT in an HttpOnly cookie. CSRF protection and server-side authorization remain in place.

The earlier local Argon2id design was replaced because the user supplied a live Supabase project with URL, publishable key, secret key and JWKS URL. Verified connectivity showed Auth and JWKS endpoints available and REST requiring the secret key. The project has email confirmation enabled, so the demo uses seeded confirmed users. This decision is hard to reverse because identity, user creation, session handling and deployment configuration depend on it.
