# RamJobsUAE web dashboard

The redesigned dashboard runs as a separate web service. Keep the existing Streamlit URL in service until Google authorization, storage and your core workflows have been verified at the new URL. The redesign uses the same Python application logic and can read the same Supabase owner workspace.

## Architecture and free hosting

| Option | Decision |
| --- | --- |
| Next.js and Vercel | Evaluated for a React UI and preview deployments. The existing Python service still needs an execution environment, and splitting the app creates an extra cross-origin session boundary. A single service is simpler for this private workspace. Vercel Hobby is intended for personal, non-commercial use and has its own resource limits. |
| React, TypeScript, Vite and Tailwind CSS | Chosen for a responsive frontend without a second server runtime in production. FastAPI serves the compiled app and the private API on the same HTTPS origin. |
| shadcn/ui and Lucide | Evaluated the component approach. The implementation uses original Tailwind/CSS-styled controls, native accessible form and dialog elements, and Lucide icons. |
| Recharts | Chosen for database-driven activity charts. The charts load separately from the main bundle. |
| Render Free Web Service | A single Docker service supports the Python API, bundled frontend, required PDF font, and HTTPS. Free services may sleep, have cold starts and use ephemeral filesystems. Keep the storage on Supabase Free and confirm current resource limits in the dashboard. |
| Existing Streamlit Community Cloud | Remains available as the fallback while the separate web deployment is tested. |

[Render free service limits](https://render.com/docs/free) · [Vercel Hobby plan](https://vercel.com/docs/plans/hobby)

## Phone-only setup

1. Open GitHub on your phone and review the Phase 3 branch. Leave the Streamlit deployment configured for its current entry point, `app.py`. Export a private workspace backup first.
2. Open Render in your phone browser, authorize access to the private repository and select **New → Web Service**. Choose the Phase 3 branch for a parallel test or `main` after review and merge. Select the **Free** instance type, Docker runtime, repository root as the root directory, and `Dockerfile.web` as the Dockerfile path. Use `/healthz` for the health check. Review the displayed plan before deploying. No paid resources are required by the app.
3. Copy the assigned HTTPS URL. In Google OAuth settings, create a separate **Web application** client or add a separate redirect to an existing client without changing the Streamlit callback. For the new service use `https://YOUR-SERVICE.onrender.com/auth/google/callback`. Add the same Google owner account as a test user if the consent screen is in testing mode.
4. Under the web service’s **Environment → Secret Files**, add `ramjobs-web.toml`. Docker loads the mounted file automatically from `/etc/secrets/ramjobs-web.toml`. Set `RAMJOBS_WEB_SETTINGS_FILE` only to override that path. An explicit path takes precedence, so clear a stale override to use the default. Generate a distinct random session secret of at least 32 characters in a password manager. Put root options before TOML tables. Use the same owner-scoped Supabase configuration as Streamlit if you want both surfaces to share records.

   ```toml
   ENABLE_LIVE_MAIL = false
   GEMINI_API_KEY = "optional_free_tier_key"
   GEMINI_MODEL = "gemini-3.5-flash-lite"

   [web]
   origin = "https://YOUR-SERVICE.onrender.com"
   owner_email = "YOUR_VERIFIED_GOOGLE_EMAIL"
   session_secret = "YOUR_LONG_UNIQUE_RANDOM_SECRET"

   [google]
   client_id = "YOUR_WEB_GOOGLE_CLIENT_ID"
   client_secret = "YOUR_WEB_GOOGLE_CLIENT_SECRET"

   [supabase]
   url = "https://YOUR-PROJECT.supabase.co"
   publishable_key = "sb_publishable_YOUR_KEY"
   owner_id = "DEDICATED_SUPABASE_AUTH_UUID"
   email = "DEDICATED_SUPABASE_AUTH_EMAIL"
   password = "DEDICATED_SUPABASE_AUTH_PASSWORD"
   ```

   Remove the optional Gemini keys if you are using local evidence selection. Follow the [Phase 2 Microsoft instructions](phase2.md#connect-a-personal-microsoft-mailbox) for the optional `[microsoft]` section and device consent. The `[permitted_autofill]` section follows the same Phase 2 configuration.
5. Redeploy and sign in using the Google owner account. Check **Profile & settings** for Supabase status and verify that known records appear. Run a dry run for an approved synthetic draft using the dry-run button. Use Settings to verify backups and CSV exports before treating the web service as your primary dashboard.
6. If Streamlit uses local SQLite, export its private JSON workspace and merge it through the web app’s backup restore. If both services already point at the same Supabase owner row, use that existing data directly. For a backup restore, historical attempts and tracker records merge, while pending approvals require review in the source workspace. Existing cloud data takes precedence.
7. On iOS Safari choose **Share → Add to Home Screen**. On Android Chrome use **Install app** or **Add to Home screen**. The installable dashboard requires a connection for private data. The service worker does not cache CVs, account data, API responses, or documents.


### Diagnose Google sign-in on Render

After saving the secret file, open **Logs** for the web service and restart the deployment if needed. Look for `Web settings file ... exists=yes readable=yes parsed=yes` and `Google OAuth local configuration validation passed`. The logs report the selected source and field names. The reader uses the Docker image’s non-root `ramjobs` user.

- `exists=no` means the selected file path is missing. Create the secret file with the exact name `ramjobs-web.toml` under **Environment → Secret Files**, or fix the explicit path override.
- `readable=no` with an existing file means the runtime user could not read the file, or the path points to a directory. Check the runtime mount and its file and parent-directory permissions.
- `readable=yes parsed=no` means the file was read but contained invalid UTF-8 or TOML. Save corrected TOML through Render’s secret file editor.
- `parsed=yes` with missing or invalid fields means the file contents reached the app. Check the field names in the log. Use the bare HTTPS service origin in `web.origin`, the verified Google owner email, the OAuth client ID from a Google **Web application** client, its matching secret, and a random session secret of at least 32 characters.

Google must list the exact public callback `https://YOUR-SERVICE.onrender.com/auth/google/callback` under the web client’s authorized redirect URIs. Local validation verifies the shape of the settings. Google verifies the client credentials and callback registration during sign-in.

## Privacy and operating limits

The Python server independently validates Google’s verified email claim. The browser receives an opaque secure session cookie. Google, Microsoft and Supabase credentials stay server-side, with write requests checked against the configured origin. One server process holds short-lived session state. A free-host sleep or restart may require Google sign-in, CV upload and Microsoft authorization again. Supabase data survives those events.

The dashboard computes statistics from stored vacancies, resume metadata, approvals, receipts and outcomes. A source status reflects its last recorded refresh. Under **Jobs → Refresh sources**, choose **Refresh all verified feeds** to update the owner’s workspace. Keep the tab open until the batch progress finishes. The opt-in GitHub schedule produces a separate public-listing snapshot. Matching uses the existing keyword score and separates observed CV evidence, stated eligibility, and job skills to verify. Salary filters use the published upper monthly AED amount when a period is stated. Employer marks are local initials treatments. The supported discovery paths are verified public employer ATS feeds, configurable public boards and manual vacancy links.

Manual submissions require employer evidence. Graph acceptance is shown separately from recipient delivery. Live mail remains opt-in, approval-gated and protected by the same Supabase delivery reservations as Streamlit. Keep the existing application available until live Google, shared storage and any enabled provider access are verified. No service has been provisioned or upgraded as part of this implementation.

## Local checks

```sh
python -m pip install -r requirements-web.txt
npm --prefix web ci
npm --prefix web test
npm --prefix web run build
python -m unittest discover -v
python -m pip install playwright
python -m playwright install chromium
python web/tests/browser_smoke.py
```

The browser suite uses a temporary synthetic database at 360, 390, 768 and 1440 pixels. Use `--screenshots ./work/screenshots` to export verification screenshots. The test backend is loopback-only. Browser smoke tests exercise dry-run email only.

## Screenshots

The screenshots use a synthetic workspace. The production app computes its metrics from the connected database.

- [Desktop overview](screenshots/overview-1440.png)
- [Mobile overview](screenshots/overview-390.png)
- [Discover Jobs](screenshots/jobs-1440.png)
- [AI Resume Studio](screenshots/studio-1440.png)
- [Desktop application board](screenshots/tracker-1440.png)
- [Mobile tracker in dark mode](screenshots/tracker-dark-390.png)


## External job portals and employer directory

In **Jobs**, enter role keywords and choose a UAE location. The form starts with your saved target role when available. For example, **Senior DevOps Engineer** creates the Naukrigulf search at `https://www.naukrigulf.com/senior-devops-engineer-jobs-in-uae`. LinkedIn, Indeed, Bayt, and Jooble also get role-specific links. GulfTalent, dubizzle, foundit Gulf, and Dubai Careers open their own listings pages. Copy a vacancy link into **Add vacancy**, then enter the title, employer, and any listing details you want to match or track. Official portal links are labeled automatically and can be filtered by source. They stay available for the same resume and application workflows as other saved vacancies.

Open **Jobs → Refresh sources → Browse the employer registry** to find a direct career page or employer site for each directory entry. A link marked **Access unconfirmed** had a blocked or unsuccessful check from the development environment. Records labeled **Verified UAE feed** are included in **Refresh all verified feeds** and the opt-in weekly snapshot. Public listing results vary over time.

Automatic feed coverage requires a documented, authorized job-search endpoint. LinkedIn’s published Job Posting API is a partner integration for publishing jobs. Public job-search feeds for the other four portals have not been verified. Portal links open directly in your browser and stay outside scheduled feed runs.

[LinkedIn Job Posting API](https://learn.microsoft.com/en-us/linkedin/talent/job-postings/api/overview) · [Naukrigulf UAE jobs](https://www.naukrigulf.com/jobs-in-uae)


### Optional Jooble import

Jooble provides a documented search API and a UAE job board. Request API access from Jooble and review the terms and limits for your account. Set `JOOBLE_API_KEY` as a private Render environment variable, or as a root-level value in the web TOML secret. After redeploying, **Jobs → Import matching jobs from Jooble** requests one page using the displayed role and location. The app keeps UAE results, stores Jooble’s original vacancy links, and uses the existing matching score to rank them. CVs and dashboard account details stay in the app. A live credential is needed to verify whether your account can return UAE results. Direct board links work independently of API setup.

[Jooble REST API](https://jooble.org/api/about) · [Jooble UAE](https://ae.jooble.org/)
