# Durable Supabase storage

A Supabase Free project is optional for discovery, tailoring and dry-run testing. It is required for live email because delivery reservations must survive a Community Cloud restart.

## Setup from a phone

1. Open [Supabase Dashboard](https://supabase.com/dashboard), create a project on the Free plan, and use Desktop site if needed. If you have an existing Phase 1 Supabase project, use **SQL Editor** to run [002_phase2_workspace.sql](../supabase/002_phase2_workspace.sql). The same migration also works for a new project.
2. In **Authentication → Users**, create a dedicated owner account with a strong random password different from your Microsoft or Google password. Confirm the address if required. Copy its UUID. In Auth settings, disable public sign-ups if this project is solely for RamJobsUAE.
3. Copy the project HTTPS URL and its **Publishable key** from project settings. Add this table in **Streamlit → Manage app → Settings → Secrets**.

   ```toml
   [supabase]
   url = "https://your-project.supabase.co"
   publishable_key = "sb_publishable_your_key"
   owner_id = "dedicated_owner_user_uuid"
   email = "dedicated_supabase_account_email"
   password = "dedicated_supabase_account_password"
   ```

4. Open **Settings** in RamJobsUAE and verify **Storage: Supabase**. In a new authenticated session, save a test record and confirm it survives reconnecting. Keep live delivery disabled while verifying.
5. For a tracker on the same Streamlit host, tap **Import existing local SQLite data**. To migrate across hosts, first export a private workspace backup from the old instance, then use **Restore from a private workspace backup** on the new instance with Supabase enabled. Repeat the import safely if needed. Existing cloud entries take priority. Historical application attempts migrate, while queued drafts and approvals require fresh review on the destination.
6. Export a workspace backup periodically. Backup restoration merges jobs, document metadata, completed or blocked submission attempts, and usage counters. Retain the current workspace when recovering a backup so later attempts continue to block duplicates. If only an older backup survives, reconcile with Sent Items before sending again.

The server authenticates as the dedicated Supabase user. The app validates the returned UUID and passes its user token to PostgREST. Row-level security restricts users to their UUID, and anonymous access has no table privilege. Each update checks the workspace revision before replacing the JSON document. This gives an atomic reservation before contacting Graph, even across sessions. The app accepts a publishable key and uses no service-role key.

The workspace holds up to 4 MiB of JSON in this release. It includes application history, queue entries, verification references and document hashes. Resume files and Microsoft access tokens live in session memory. The free Supabase plan may pause inactive projects. When configured cloud storage is unavailable, the app reports the failure instead of switching to another store.

[Supabase row-level security](https://supabase.com/docs/guides/database/postgres/row-level-security)
