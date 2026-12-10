# RamJobsUAE roadmap

## Implemented in Phase 2

- Owner-scoped Supabase persistence, SQLite migration, private backups and versioned merge restore.
- Consent-based Gemini evidence selection, local fallback, original and tailored views, single-column PDF and DOCX, and editable employer-specific cover letters and email drafts.
- Approval queue, manual employer application receipts, dry runs, and a Microsoft Graph adapter with single-attempt reservations.
- Owner-configured bookmarklet autofill for permitted text fields on an exact employer page.
- UAE employer research registry with a separately verified live feed subset.

## Remaining work

- Verify actual personal Microsoft consent and live delivery against the owner's configured tenant and mailbox after explicit authorization. Complete a hosted Supabase persistence check with the owner's configured free project.
- Expand automated employer coverage as additional permitted UAE listing APIs are verified. The directory exposes manual career links for employers without a verified feed.
- Extend the evidence vocabulary and test more scripts for PDF exports. Template and wording improvements must preserve exact source evidence and owner review.
- Add browser-specific setup examples only for employer sites that grant permission. Keep human handling of CAPTCHA, consent prompts and final employer submission.
- Add manual recruiter response status and consider an opt-in read integration as a separate permission decision. The current Microsoft flow uses delegated Mail.Send only.

Keep additional monthly spend at zero. Any future paid service requires approval and must fit within INR 3,000 per month.
