# RamJobsUAE

[Phase 3 web dashboard and phone deployment](docs/phase3-web.md)

[Phase 2 phone setup and Microsoft connection](docs/phase2.md) · [Supabase storage and migration](docs/supabase.md)

A private, phone-friendly UAE job finder and application tracker. Upload a PDF or DOCX CV or paste text, fetch current employer listings, filter them, and review how your CV matches. Open the original employer listing to apply yourself and record the result in your tracker.

## Deploy from your phone

1. Merge the Phase 1 pull request on GitHub. Keep the repository private.
2. Sign in to [Streamlit Community Cloud](https://share.streamlit.io/) with GitHub. Authorize access to `SrinivasRam176/RamJobsUAE` when prompted. Use your phone browser’s desktop-site view if a control is hidden.
3. Choose **Create app**, then select the repository, branch `main`, and entry point `app.py`. Pick an app subdomain and Python 3.12 in **Advanced settings**. Streamlit’s app URL will be `https://YOUR-APP.streamlit.app`.
4. In [Google Auth Platform](https://console.cloud.google.com/auth/overview), create or choose a project without enabling billing. Configure the consent screen, add your own account as a test user if applicable, and create a **Web application** OAuth client under **Clients**. Add `https://YOUR-APP.streamlit.app/oauth2callback` as an **Authorized redirect URI**. Copy the client ID and client secret into Streamlit’s **Advanced settings → Secrets**, using this template. Replace every example value. Generate a long random cookie secret in your password manager.

   ```toml
   [owner]
   email = "YOUR_GOOGLE_EMAIL"

   [auth]
   redirect_uri = "https://YOUR-APP.streamlit.app/oauth2callback"
   cookie_secret = "YOUR_LONG_RANDOM_SECRET"
   client_id = "YOUR_GOOGLE_OAUTH_CLIENT_ID"
   client_secret = "YOUR_GOOGLE_OAUTH_CLIENT_SECRET"
   server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"
   ```

5. Deploy, then set the app to **Private** under **Share** if your Community Cloud account supports it. Use your own Google account to sign in. The dashboard also enforces the configured owner email independently. Add the app to your home screen from Safari or Chrome.
6. Open **CV and target role**, then choose **Find UAE jobs**. In **My tracker**, review filters, match details and employer links. Tap **Export tracker CSV** periodically to save a copy to your phone.

### Troubleshoot Google sign-in

- For this deployment, register `https://ramjobsuae.streamlit.app/oauth2callback` in Google as an **Authorized redirect URI** and use that exact URL as `redirect_uri` in Streamlit Secrets. If you chose a different app subdomain, use that subdomain in both places. Use a Google OAuth client of type **Web application** and add the owner’s Google account to **Test users** if the consent screen is in testing mode.
- Keep `redirect_uri` and `cookie_secret` under `[auth]`. Put all three Google credentials (`client_id`, `client_secret`, and `server_metadata_url`) either directly under `[auth]` for Streamlit’s default provider, as shown above, or together in a lowercase `[auth.google]` table for the named Google provider. Put the owner’s email under `[owner]` and use a randomly generated cookie secret of at least 32 characters.
- If clicking **Sign in with Google** returns HTTP 500 before Google opens, confirm Community Cloud deployed the latest `main` and installed `requirements.txt`. This app declares `streamlit[auth]`, Authlib, and `httpx` because the Starlette login route needs the HTTP client. Use **Manage app** to review dependency-install errors or reboot the app after the fix is deployed. Keep client secrets, cookies, and callback query strings private when sharing logs.

[Streamlit deployment guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app) · [Streamlit Google sign-in guide](https://docs.streamlit.io/develop/tutorials/authentication/google)

## Listings, filters, and match scores

- Default sources are Careem via Greenhouse, Binance via Lever, and Accor via the SmartRecruiters company Posting API. The Phase 2 employer registry exposes additional verified feeds. Discoveries are public GET requests. Use **Check another public employer board** with a company’s published board slug, or save an original listing URL manually. Result counts vary by employer and availability.
- Salary and experience filters use phrases in the employer’s description. The salary filter compares your minimum with the upper stated AED amount when the listing specifies a monthly or annual period. Yearly figures are divided by 12. Enable or disable unstated results in the filter panel. Overseas eligibility shows the original phrase when the app detects a restriction or invitation. Read the employer’s terms before applying.
- A maximum of 55 points comes from title overlap with the target role, or your CV if the role is blank. A maximum of 45 points comes from CV overlap with the job description. Each component uses unique normalized keywords. The visible breakdown lists matched terms and other terms to review. A score measures textual overlap.
- Canonical URLs remove common referral parameters and recognize common ATS URL variants. Refreshes preserve your notes and status. Postings with unrelated URLs can still represent the same vacancy. Tracker entries remain available when a posting closes. Use the original listing to check availability.
- Scanned PDFs need copied text or a text-exported PDF. Upload limits are 5 MB per document and 25 pages for PDFs. Uploaded CV files and extracted master text stay in the app session. An approved application draft can contain CV excerpts in its email text. The Gemini workflow shares only fixed skill labels and anonymous evidence indices after consent.

[Greenhouse Job Board API](https://developers.greenhouse.io/job-board.html) · [Lever Postings API](https://github.com/lever/postings-api) · [SmartRecruiters Posting API](https://developers.smartrecruiters.com/reference/posting-api)

## Storage, cost, and scheduled discovery

Without a configured Supabase workspace, the dashboard uses SQLite at the original `~/.uae-job-agent/jobs.db` path by default. An existing local database upgrades when first opened. Community Cloud can recreate its filesystem during redeploys or restarts. Export CSV frequently. Use the private workspace JSON in **Settings** for merge restore, and keep CSV for tracker reference. Treat both downloads as private. The [Supabase setup guide](docs/supabase.md) covers durable storage, migration and backup.

GitHub Actions tests run on relevant pull requests and on demand. The discovery workflow checks all verified boards and is available via **Actions → UAE job discovery → Run workflow** after merge. To enable the Monday 05:23 UTC schedule, add repository variable `ENABLE_SCHEDULED_DISCOVERY` with value `true` under **Settings → Secrets and variables → Actions → Variables**. Scheduled workflows on GitHub run from the default branch and can be delayed. Download the seven-day `uae-jobs` artifact from the run page. It contains public listings and source outcomes. Scheduled snapshots are separate from the private dashboard tracker. Use the app’s refresh button for the latest in-app view.

Both workflows use read-only repository access, a five-minute job cap, one Ubuntu runner per run, and concurrency controls. Discovery is bounded to five Lever pages and 20 SmartRecruiters details. Start with scheduled discovery disabled, check your account’s included private-repository minutes and artifact allowance, and leave paid spending disabled. Community Cloud and public listing APIs can be used with zero additional spend subject to their limits. The future ceiling is INR 3,000/month and any paid service requires approval.

## Local development

```sh
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -v
RAMJOBS_LOCAL_ONLY=1 .venv/bin/streamlit run app.py --server.address 127.0.0.1
.venv/bin/python -m discovery --output snapshots/uae-jobs.json
```

Use the loopback-only mode for local development. Run the default authenticated mode for a shared or cloud dashboard. Keep CVs, databases, tracking exports, and secrets outside version control.

[Project roadmap](docs/roadmap.md)
