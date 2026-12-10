# Phase 2 setup from a phone

RamJobsUAE uses Google to identify the dashboard owner. Microsoft authorization is separate and lets the owner send from a personal Hotmail, Outlook.com, or Live.com mailbox. The default workflow is a dry run.

## Deploy the update

1. Review and merge the Phase 2 pull request on GitHub. Keep the repository and Community Cloud app private.
2. Open **Manage app** on the deployed dashboard. Reboot from Community Cloud if the update has yet to load, and check the build logs. Community Cloud installs the Python requirements and the DejaVu PDF font package.
3. Preserve the existing Google OAuth settings and owner email. Sign in, then use the **Navigate** menu to open each page. A device-width browser can use the same paths as desktop.
4. In **Settings**, download a private workspace backup. Existing tracker records can also be exported as CSV under **My tracker**.

## Resume Studio and Gemini

1. Use **CV and target role** to upload a master PDF or DOCX or paste the text. Select up to five saved jobs in **AI Resume Studio**.
2. Use local evidence selection immediately, or obtain a Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey) for a free-tier project. Choose a model that supports structured JSON and is listed in your project as available on the free tier. The default is `gemini-3.5-flash-lite` and can be changed as models retire. Store these as root-level values before any TOML section in **Manage app → Settings → Secrets**.

   ```toml
   GEMINI_API_KEY = "your_key"
   GEMINI_MODEL = "gemini-3.5-flash-lite"
   ENABLE_LIVE_MAIL = false
   ```

3. To use Gemini, select the processing consent box before requesting a batch. Each request contains only fixed skill labels and anonymous row indices. The app reconstructs evidence locally from verbatim CV lines, and never asks the model to invent or rewrite details. If quota, configuration, or model validation fails, the same resume can be prepared with local selection.
4. Compare the original with the tailored highlights. Review which skills are inferred from the source text. Update the master CV if the source evidence itself needs correction. Save a PDF or DOCX and download the editable cover letter. The resume uses single-column, selectable text. For scripts outside the PDF font’s coverage, use DOCX. Scanned PDFs need pasted text or a text-exported PDF.
5. Manage the Studio match threshold and local daily request cap in **Settings**. **Analytics** reports attempts against the local cap in UTC. The Gemini service applies separate limits by model, location, and project.

[Gemini models](https://ai.google.dev/gemini-api/docs/models) · [Gemini terms and data use](https://ai.google.dev/gemini-api/terms) · [Gemini rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)

## Connect a personal Microsoft mailbox

1. Open [Microsoft Entra app registrations](https://entra.microsoft.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade) in your phone browser. Use **Desktop site** if the portal hides navigation. Sign in with an identity allowed to register an app in an existing Entra directory. Directory registration access varies by account and tenant. The mailbox you connect later can be your personal Hotmail address.
2. Under **App registrations → New registration**, choose **Personal Microsoft accounts only**, or choose the option that includes organizational directories and personal Microsoft accounts if the portal offers that combination. Device code flow uses the personal `consumers` endpoint and does not need a redirect URI.
3. Copy the **Application (client) ID**. Under **Authentication**, enable **Allow public client flows**. Under **API permissions**, add **Microsoft Graph → Delegated permissions → Mail.Send**. Remove any unused Graph permission such as User.Read. This flow uses Microsoft’s standard identity scopes and excludes offline access. The mailbox permission is delegated Mail.Send. Public client registration does not require a client secret.
4. Add the following table to **Streamlit Secrets** alongside the existing Google and Supabase tables. Set the email to the Microsoft sign-in address Microsoft reports for the mailbox.

   ```toml
   [microsoft]
   client_id = "your_application_client_id"
   account_email = "your_address@hotmail.com"
   ```

5. In RamJobsUAE, open **Settings → Connect Hotmail Account**. Copy the short code, open Microsoft verification, enter it and consent to the requested access with the intended personal account. Return to the original dashboard tab and tap **Finish Microsoft connection**. Verify the connected message. Reconnect when the session or token expires. Credentials are entered only at Microsoft. The app keeps the short-lived access token in server session memory and clears it on disconnect or dashboard sign-out.
6. With `ENABLE_LIVE_MAIL = false`, queue and dry-run an application. Supply a recruitment address and the official employer page that publishes it, review the exact attachment and email, then approve it in **Application Queue**. If the employer gives only a portal or form, use the employer website route. The app relies on the owner to verify the address against its official source.
7. After verifying storage and dry runs, set the root-level `ENABLE_LIVE_MAIL = true` only if you want real mail. Live sending requires working Supabase storage, a connected mailbox, approval of the exact payload, and a separate per-email confirmation. Keep within your chosen daily attempt limit. A failed or uncertain attempt is never automatically retried. The queue also blocks an identical recipient, subject and message across different vacancy URLs. If switching browsers causes the Streamlit session to expire during device authorization, return promptly or use split-screen where supported.

[Microsoft device code flow](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-device-code) · [Microsoft Graph sendMail](https://learn.microsoft.com/en-us/graph/api/user-sendmail)

### Submission evidence

- **Accepted by Microsoft** records Graph HTTP 202 and any returned request ID. Recipient delivery remains unverified.
- **Failed** records a definitive Microsoft client error. **Unconfirmed** covers a timeout, server error, or an interrupted attempt whose outcome was never stored. Check Outlook Sent Items and optionally record your observation in **Sent Applications**.
- **Confirmed on employer site** requires the owner to record a receipt or confirmation reference. The app opens employer pages for manual submission.
- Resume files are kept in the session or on your phone. If the session ends before an approved send, reattach the exact downloaded file. Its SHA-256 digest must match the approved attachment.

## Employer registry and permitted autofill

The registry in `data/employers.json` separates active verified boards from employer research candidates and blocked checks. In the web dashboard, choose **Jobs → Refresh sources → Refresh all verified feeds**. The app works through batches of up to three and shows failures alongside successful checks. The weekly GitHub workflow checks all verified boards and publishes its results as a downloadable snapshot. Set up additional sources only where the company exposes a documented public feed. Workable uses the public company widget API and imports up to 100 matching listings per board refresh. Apt Resources is listed as the recruiting source. Ashby support is available for a public board that can be verified in your deployment; the checks from this environment returned HTTP 403.

[Workable public career-page API](https://help.workable.com/hc/en-us/articles/115012771647-Using-the-Workable-API-to-create-a-careers-page)

Manual application links work without a browser adapter. For an employer page that explicitly permits autofill, an owner can register exact CSS selectors for text fields in Secrets. The adapter is a user-triggered bookmarklet and requires a browser that supports JavaScript bookmarks. The example uses reserved domains. Replace them only after obtaining site-specific permission.

```toml
[permitted_autofill]
form_url = "https://example.com/careers/application"
permission_url = "https://example.com/careers/automation-policy"

[permitted_autofill.selectors]
name = "#full-name"
email = "#contact-email"
phone = "#phone"
summary = "#summary"
cover_letter = "#cover-letter"
```

In **Settings → Permitted browser autofill**, review the permission link. Copy the script into a bookmark URL and save it. Prepare the field JSON, open the exact employer page and run the bookmark. Paste the JSON when prompted, then review the fields. Use the original employer controls to submit. If your mobile browser restricts JavaScript bookmarks or the site adds a challenge, complete the form manually. No employer-specific adapter is enabled by default.

## Cost and privacy

Use Streamlit Community Cloud, a Supabase Free project and a Gemini model eligible for its free tier. Keep billing and paid spending disabled. Free tiers can impose quotas, idle pauses, storage limits and plan changes. Microsoft personal accounts also have sending limits and abuse controls. Use manual entry and the local resume selector whenever a service is unavailable.

CV files stay in the app session. An email draft can contain CV excerpts you choose to include. The tracker, email drafts, approvals, document metadata, receipts and submission results are private workspace data. Store backups on your phone in a private location, because the JSON and CSV files include personal tracking data. Model and mailbox credentials belong in Streamlit Secrets. Microsoft tokens and raw CVs are outside the database and backups.

[Durable storage and migration](supabase.md)
