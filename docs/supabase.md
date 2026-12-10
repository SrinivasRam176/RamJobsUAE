# Preparing persistent storage

Phase 1 ships [the SQL schema](../supabase/001_applications.sql). Runtime storage remains SQLite. There is no live Supabase project requirement or Supabase credential in the app.

When ready to integrate on a free plan, create a private Supabase project and run the SQL in its SQL Editor. The schema keys application records by the authenticated user and canonical vacancy URL. Row-level security allows authenticated users to read and modify only their own rows, with anonymous access revoked. CV data is outside this schema.

Before switching the app, integrate Supabase Auth and pass its user-scoped JWT to the database client, then validate read, edit, delete, and cross-account denial with two test accounts. The Streamlit Google identity cookie alone cannot authorize Supabase rows. Store the project URL and publishable key in the deployment settings if needed. Keep privileged keys out of the UI, Actions, and repository.

For migration, export the SQLite tracker before changing storage. Build a repeatable importer that normalizes URLs, resolves any legacy duplicate tracking records explicitly, and preserves notes, statuses, and known dates. Test using synthetic data, compare imported counts and statuses, and keep the SQLite export through the cutover.
