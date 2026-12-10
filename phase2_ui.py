"""Mobile Streamlit surfaces for the resume studio and application workflow."""

from collections import Counter
from hashlib import sha256
import json
import time
from collections.abc import Mapping

import streamlit as st

from application_engine import (
    ApplicationError, MICROSOFT_DEVICE_PAGE, document_metadata, enqueue, finish_microsoft, manual_confirmation,
    microsoft_client, record_ai, record_sent_evidence, reserve_ai, review, send_application, start_microsoft,
    utcnow, visible_status,
)
from autofill import adapter
from engine import explain_match
from phase2_store import (
    CloudTracker, SQLiteWorkspace, StorageError, SupabaseWorkspace, migrate_sqlite, restore_backup, sqlite_snapshot,
)
from resume_studio import DEFAULT_MODEL, application_copy, evidence, render_docx, render_pdf, tailor
from tracker import canonical_url
from tracker import canonical_url

DOCUMENT_TYPES = {
    "PDF": ("pdf", "application/pdf", render_pdf),
    "DOCX": ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", render_docx),
}


def secret(key, default=None):
    try:
        return st.secrets.get(key, default)
    except FileNotFoundError:
        return default


def open_workspace():
    config = secret("supabase")
    if config is None:
        return SQLiteWorkspace(), None
    if "phase2_cloud" not in st.session_state:
        st.session_state.phase2_cloud = SupabaseWorkspace(config)
    store = st.session_state.phase2_cloud
    return store, CloudTracker(store)


def _label(job):
    return f"{job['title']} · {job['company'] or 'Employer unstated'}"


def studio(store, state, records, cv, roles):
    st.subheader("AI Resume Studio")
    if not cv:
        st.info("Upload or paste your master CV in CV and target role.")
    if not records:
        st.info("Save vacancies in Discover Jobs to tailor a resume.")
        return
    threshold = state["settings"]["match_threshold"]
    choices = {job["url"]: job for job in records
               if explain_match(cv, roles, job)["score"] >= threshold}
    if not choices:
        st.info("No vacancies meet the match threshold. Adjust it in Settings.")
        return
    selections = _choose_vacancies(choices)
    consent = st.checkbox("Allow Gemini to process skill labels and anonymous evidence IDs for this request")
    st.caption("Your CV text, name, contact details and the employer's job description stay out of AI requests.")
    key = secret("GEMINI_API_KEY", "")
    model = secret("GEMINI_MODEL", DEFAULT_MODEL)
    if not key and consent:
        st.info("Gemini is unconfigured. The local evidence selector is available.")
    if st.button("Tailor selected resumes", type="primary", disabled=not (cv and selections)):
        drafts = {}
        with st.spinner("Selecting CV evidence…"):
            for url in selections:
                vacancy = choices[url]
                candidates, _ = evidence(cv, vacancy["description"] or "", job_title=vacancy["title"])
                permitted = consent and bool(key) and bool(candidates) and reserve_ai(store)
                result = tailor(cv, vacancy, consent=permitted, api_key=key, model=model)
                if permitted:
                    record_ai(store, result["ai_outcome"])
                subject, letter, email = application_copy(vacancy, result)
                drafts[url] = {"job": vacancy, "result": result, "files": {},
                               "subject": subject, "letter": letter, "email": email}
        st.session_state.resume_drafts = drafts
        st.session_state.resume_cv_digest = sha256(cv.encode()).hexdigest()
    if st.session_state.get("resume_cv_digest") != sha256(cv.encode()).hexdigest():
        st.session_state.pop("resume_drafts", None)
        st.session_state.pop("resume_cv_digest", None)
    for url, draft in st.session_state.get("resume_drafts", {}).items():
        draft_key = sha256(url.encode()).hexdigest()
        with st.expander(_label(draft["job"])):
            _resume_draft(store, draft, draft_key)



def _choose_vacancies(choices):
    selected = st.session_state.setdefault("studio_selected", [])
    selected[:] = [url for url in selected if url in choices]
    query = st.text_input("Find saved vacancies to tailor", max_chars=100).casefold().strip()
    matches = [url for url, job in choices.items()
               if not query or query in _label(job).casefold()]
    pages = (len(matches) + 7) // 8
    page = st.number_input("Vacancy results page", 1, pages) if pages > 1 else 1

    def toggle(url, widget):
        if st.session_state[widget]:
            if url not in selected and len(selected) < 5:
                selected.append(url)
        elif url in selected:
            selected.remove(url)

    for url in matches[(page - 1) * 8 : page * 8]:
        widget = "studio-vacancy-" + sha256(url.encode()).hexdigest()
        st.checkbox(_label(choices[url]), value=url in selected, key=widget,
                    on_change=toggle, args=(url, widget), disabled=len(selected) >= 5 and url not in selected)
    st.caption(f"{len(selected)} of 5 vacancies selected")
    return selected

def _resume_draft(store, draft, draft_key):
    result = draft["result"]
    st.caption(result["method"])
    if result["ai_outcome"] in {"quota_or_rate_limit", "failed"}:
        st.info("Gemini was unavailable for this draft. Local evidence selection was used.")
    st.markdown("**Original CV**")
    st.text(result["original"])
    st.markdown("**Tailored highlights**")
    if not result["bullets"]:
        st.info("The master CV did not yield evidence in the current skills vocabulary.")
    st.text("\n".join([*result["summary"], ", ".join(result["skills"]), *result["bullets"]]))
    letter = st.text_area("Cover letter", draft["letter"], key="letter-" + draft_key, max_chars=12000)
    st.download_button("Download cover letter", letter, file_name="cover-letter.txt",
                       key="letter-download-" + draft_key)
    file_format = st.selectbox("Resume format", list(DOCUMENT_TYPES), key="format-" + draft_key)
    extension, mime, render = DOCUMENT_TYPES[file_format]
    if extension not in draft["files"] and st.button("Prepare resume file", key="generate-" + draft_key):
        try:
            generated = render(result)
            job_key = canonical_url(draft["job"]["url"])
            store.mutate(lambda state: document_metadata(state, job_key, extension, generated))
            draft["files"][extension] = generated
        except StorageError:
            raise
        except (ValueError, RuntimeError):
            st.error("Could not create that resume format. Try DOCX or review the source text.")
    attachment = draft["files"].get(extension)
    if attachment:
        st.download_button("Download resume", attachment, f"Resume.{extension}", mime,
                           key="download-" + draft_key)
    with st.form("new-application-" + draft_key):
        channel = st.radio("Application route", ["Employer website", "Microsoft email"])
        recipient = st.text_input("Recruitment email from the employer", max_chars=254)
        evidence = st.text_input("Official source confirming the email address", max_chars=1000)
        verified = st.checkbox("I verified the address on an official employer source")
        subject = st.text_input("Email subject", draft["subject"], max_chars=250)
        email = st.text_area("Email message", draft["email"], max_chars=12000)
        if st.form_submit_button("Add to review queue"):
            try:
                if channel == "Microsoft email" and not recipient.strip():
                    raise ApplicationError("Enter a verified recruitment address for Microsoft email.")
                key = enqueue(store, draft["job"], recipient=recipient if channel == "Microsoft email" else "",
                              evidence_url=evidence, verified=verified, subject=subject, body=email,
                              extension=extension if attachment else "", attachment=attachment or b"")
                if attachment:
                    attachments = st.session_state.setdefault("queue_attachments", {})
                    attachments[key] = attachment
                    while len(attachments) > 5:
                        del attachments[next(iter(attachments))]
                st.success("Added. Review and approve it in Application Queue.")
            except ApplicationError as error:
                st.warning(str(error))


def _queued_item(store, key, item):
    st.caption(f"{item['channel'].title()} · {item['status'].title()}")
    if item["channel"] == "email":
        st.text(f"To: {item['recipient']}")
        st.text(item["subject"])
        st.text(item["body"])
        st.link_button("Check official recruitment address", item["evidence_url"])
        st.caption(f"Approved file: {item['attachment_format'].upper()} · SHA-256 {item['attachment_sha256'][:16]}…")
    else:
        st.link_button("Open employer application", item["job_url"])
    if item["status"] == "draft":
        if st.button("Approve reviewed application", key="approve-" + key):
            review(store, key, "approve")
            st.rerun()
    else:
        if item["channel"] == "email":
            _delivery_controls(store, key, item)
        else:
            with st.form("receipt-" + key):
                receipt = st.text_input("Employer confirmation reference or receipt", max_chars=500)
                if st.form_submit_button("Record confirmed submission"):
                    manual_confirmation(store, key, receipt)
                    st.rerun()
    if st.button("Remove from queue", key="remove-" + key):
        review(store, key, "remove")
        st.session_state.get("queue_attachments", {}).pop(key, None)
        st.rerun()


def _delivery_controls(store, key, item):
    attachment = st.session_state.get("queue_attachments", {}).get(key)
    if attachment is None:
        uploaded = st.file_uploader("Reattach the exact reviewed resume", type=[item["attachment_format"]],
                                    key="reattach-" + key)
        attachment = uploaded.getvalue() if uploaded else None
    if attachment is not None:
        st.download_button("Review attached resume", attachment, f"Resume.{item['attachment_format']}",
                           key="queued-download-" + key)
    if st.button("Run dry run", key="dry-" + key, disabled=attachment is None):
        send_application(store, key, attachment, dry_run=True)
        st.success("Dry run validated the recipient and file. No Microsoft request was sent.")
    session = st.session_state.get("microsoft_token") or {}
    token = session.get("token", "") if session.get("expires_at", 0) > time.time() else ""
    enabled = secret("ENABLE_LIVE_MAIL", False) is True and store.durable
    if not enabled or not token:
        st.caption("Live sending requires durable Supabase storage, live mail enabled, and a connected Microsoft account.")
        return
    with st.form("send-" + key):
        confirm = st.checkbox(f"I approve sending this exact email and resume to {item['recipient']} now")
        if st.form_submit_button("Send one live email"):
            send_application(store, key, attachment, token=token, dry_run=False, live_enabled=enabled,
                             explicit_confirmation=confirm)
            st.rerun()


def application_queue(store, state, records):
    st.subheader("Application Queue")
    if records:
        with st.expander("Queue a manual employer application"):
            jobs = {job["url"]: job for job in records}
            url = st.selectbox("Employer vacancy", list(jobs), format_func=lambda key: _label(jobs[key]))
            if st.button("Add manual application"):
                try:
                    enqueue(store, jobs[url])
                except ApplicationError as error:
                    st.warning(str(error))
                else:
                    st.rerun()
    pending = [item for item in state["queue"].items() if item[1]["status"] in {"draft", "approved"}]
    if not pending:
        st.info("There are no applications to review.")
    for key, item in reversed(pending):
        with st.expander(_label(item)):
            try:
                _queued_item(store, key, item)
            except ApplicationError as error:
                st.warning(str(error))


def history(store, state):
    st.subheader("Sent Applications")
    labels = {
        "accepted": "Accepted by Microsoft · delivery not verified", "failed": "Failed · Microsoft rejected the request",
        "unconfirmed": "Unconfirmed · check Sent Items before any manual action",
        "confirmed_manual": "Confirmed on employer site", "sending": "Attempt in progress",
    }
    items = [(key, item) for key, item in state["queue"].items() if visible_status(item) in labels]
    if not items:
        st.info("No application submission attempts recorded.")
    for key, item in reversed(items):
        with st.expander(_label(item)):
            st.text(labels[visible_status(item)])
            if item.get("finished_at") or item.get("attempted_at"):
                st.caption(item.get("finished_at") or item.get("attempted_at"))
            if item.get("http_status"):
                st.text(f"Microsoft HTTP status: {item['http_status']}")
            if item.get("graph_request_id"):
                st.text(f"Microsoft request reference: {item['graph_request_id']}")
            if item.get("receipt"):
                st.text(item["receipt"])
            if item.get("sent_items_evidence"):
                st.caption("Owner reported seeing this message in Microsoft Sent Items.")
                st.text(item["sent_items_evidence"])
            if item["channel"] == "email" and visible_status(item) in {"accepted", "unconfirmed"}:
                with st.form("sent-evidence-" + key):
                    reference = st.text_input("Sent Items reference after checking Outlook", max_chars=500)
                    if st.form_submit_button("Record Sent Items evidence"):
                        try:
                            record_sent_evidence(store, key, reference)
                            st.rerun()
                        except ApplicationError as error:
                            st.warning(str(error))


def analytics(state, records):
    st.subheader("Analytics")
    current = state["usage"].get(utcnow().date().isoformat(), {})
    st.metric("Saved vacancies", len(records))
    st.metric("Gemini requests today (UTC)", f"{current.get('ai_attempts', 0)} / {state['settings']['daily_ai_limit']}")
    st.metric("Live email attempts today (UTC)", f"{current.get('send_attempts', 0)} / {state['settings']['daily_send_limit']}")
    st.caption("Gemini counts show this app’s requests. Google manages the project’s actual quota.")
    for status, count in sorted(Counter(visible_status(item) for item in state["queue"].values()).items()):
        st.text(f"{status.replace('_', ' ').title()}: {count}")


def settings(store, state):
    st.subheader("Settings")
    with st.form("limits"):
        threshold = st.slider("Minimum Studio match score", 0, 100, state["settings"]["match_threshold"])
        daily = st.number_input("Daily live email attempt limit (UTC)", 1, 20, state["settings"]["daily_send_limit"])
        ai = st.number_input("Daily Gemini request limit (UTC)", 0, 20, state["settings"]["daily_ai_limit"])
        if st.form_submit_button("Save limits"):
            store.mutate(lambda data: data["settings"].update(
                match_threshold=threshold, daily_send_limit=daily, daily_ai_limit=ai,
            ))
            st.rerun()
    _microsoft_settings()
    _autofill_settings()
    st.write("Storage: Supabase" if store.durable else "Storage: SQLite on the app host")
    snapshot = state if store.durable else sqlite_snapshot(store)
    backup = json.dumps({"version": 1, "workspace": snapshot}, ensure_ascii=False, separators=(",", ":"))
    st.download_button("Download private workspace backup", backup, "ramjobs-workspace.json", "application/json")
    with st.expander("Restore from a private workspace backup"):
        st.caption("Merges tracker, document metadata and submission history. Existing records take priority.")
        uploaded = st.file_uploader("Workspace backup", type=["json"])
        confirm = st.checkbox("I own this backup and want to merge it")
        if st.button("Restore backup", disabled=not (uploaded and confirm)):
            try:
                count = restore_backup(store, uploaded.getvalue())
                st.success(f"Restored workspace records. The workspace contains {count} saved vacancies.")
            except StorageError as error:
                st.warning(str(error))
    if store.durable and st.button("Import existing local SQLite data"):
        try:
            count = migrate_sqlite(store)
            st.success(f"Cloud tracker now contains {count} vacancies.")
        except StorageError as error:
            st.warning(str(error))


def _microsoft_settings():
    st.markdown("**Microsoft mailbox**")
    config = secret("microsoft")
    if not isinstance(config, Mapping) or not config.get("client_id") or not config.get("account_email"):
        st.info("Add the Microsoft public client registration in Streamlit Secrets to connect a mailbox.")
        return
    token = st.session_state.get("microsoft_token", {})
    if token.get("expires_at", 0) > time.time():
        st.success("Personal Microsoft account connected for this session.")
        if st.button("Disconnect Microsoft account"):
            for key in ("microsoft_token", "microsoft_flow", "microsoft_msal"):
                st.session_state.pop(key, None)
            st.rerun()
        return
    if st.button("Connect Hotmail Account"):
        try:
            client = microsoft_client(config["client_id"])
            st.session_state.microsoft_flow = start_microsoft(client)
            st.session_state.microsoft_msal = client
        except Exception:
            st.error("Microsoft could not start authorization. Check the public client registration.")
    flow = st.session_state.get("microsoft_flow")
    if flow:
        st.code(flow["user_code"], language=None)
        st.link_button("Open Microsoft verification", MICROSOFT_DEVICE_PAGE)
        st.caption("Enter the code on Microsoft’s page and return to this tab.")
        if st.button("Finish Microsoft connection"):
            try:
                token = finish_microsoft(st.session_state.microsoft_msal, flow, config["account_email"])
            except ApplicationError as error:
                st.warning(str(error))
            except Exception:
                st.error("Microsoft authorization could not be checked. Try again.")
            else:
                if token:
                    st.session_state.microsoft_token = token
                    st.session_state.pop("microsoft_flow", None)
                    st.session_state.pop("microsoft_msal", None)
                    st.rerun()
                st.info("Microsoft has not confirmed authorization yet.")


def _autofill_settings():
    config = secret("permitted_autofill", {})
    with st.expander("Permitted browser autofill"):
        if not config:
            st.caption("No employer form adapters are configured. Use the employer link for manual applications.")
            return
        if not st.checkbox("I confirmed this employer permits the form adapter"):
            return
        try:
            javascript = adapter(config["form_url"], config["permission_url"], config["selectors"])
        except (ApplicationError, KeyError, TypeError):
            st.warning("Check the configured form URL, permission source and field selectors.")
            return
        st.link_button("Review employer permission", config["permission_url"])
        st.code(javascript, language="javascript")
        st.caption("Install the code as a bookmark URL if your browser supports bookmarklets. Run it on the exact employer page.")
        with st.form("autofill-fields"):
            name = st.text_input("Name", max_chars=120)
            email = st.text_input("Email", max_chars=254)
            phone = st.text_input("Phone", max_chars=50)
            summary = st.text_area("Summary", max_chars=5000)
            cover = st.text_area("Cover letter", max_chars=12000)
            if st.form_submit_button("Prepare copyable form values"):
                st.code(json.dumps(dict(name=name, email=email, phone=phone, summary=summary, cover_letter=cover)),
                        language="json")
