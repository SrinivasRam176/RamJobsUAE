"""Approval, evidence and single-attempt application delivery."""

from base64 import b64encode
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import re
import time
from uuid import UUID, uuid4

import httpx

from tracker import canonical_url

GRAPH_ENDPOINT = "https://graph.microsoft.com/v1.0/me/sendMail"
MICROSOFT_DEVICE_PAGE = "https://www.microsoft.com/link"
MAIL_SCOPE = ("https://graph.microsoft.com/Mail.Send",)
PERSONAL_TENANT = "9188040d-6c67-4c5b-b112-36a304b66dad"
EMAIL = re.compile(r"[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+")
MIME_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
PENDING_SECONDS = 120
ALREADY_APPLIED = {"Applied", "Interview", "Offer", "Rejected", "Withdrawn"}


def already_applied(job):
    return job and (job.get("applied_at") or job.get("status") in ALREADY_APPLIED)


class ApplicationError(ValueError):
    pass


def utcnow():
    return datetime.now(timezone.utc)


def public_link(value):
    from urllib.parse import urlsplit

    try:
        canonical_url(value)
        if urlsplit(value).scheme != "https":
            raise ValueError
    except (AttributeError, ValueError):
        raise ApplicationError("Provide an official HTTPS link.") from None
    return value.strip()


def document_metadata(state, job_key, extension, attachment):
    if extension not in MIME_TYPES or not attachment or len(attachment) > 2_500_000:
        raise ApplicationError("Attach a PDF or DOCX up to 2.5 MB.")
    if not attachment.startswith(b"%PDF-" if extension == "pdf" else b"PK\x03\x04"):
        raise ApplicationError("The attachment does not match its file extension.")
    digest = sha256(attachment).hexdigest()
    state["documents"].setdefault(f"{job_key}|{digest}", {
        "sha256": digest, "job_url": job_key, "format": extension,
        "bytes": len(attachment), "created_at": utcnow().isoformat(),
    })
    return digest



def message_identity(recipient, subject, body):
    fields = [recipient.lower(), " ".join(subject.split()).casefold(), " ".join(body.split()).casefold()]
    return sha256(json.dumps(fields, ensure_ascii=False).encode()).hexdigest()

def enqueue(store, job, *, recipient="", evidence_url="", verified=False, subject="", body="",
            extension="", attachment=b""):
    job_key = canonical_url(job["url"])
    if already_applied(job):
        raise ApplicationError("The tracker already records an application for this vacancy.")
    recipient = recipient.strip().lower()
    channel = "email" if recipient else "manual"
    if channel == "email":
        if not EMAIL.fullmatch(recipient) or len(recipient) > 254 or not verified:
            raise ApplicationError("Verify the recruitment address against an official employer source.")
        evidence_url = public_link(evidence_url)
        if not subject.strip() or not body.strip() or len(subject) > 250 or len(body) > 12000:
            raise ApplicationError("Provide an email subject and body within the displayed limits.")
        if any(character in subject for character in "\r\n"):
            raise ApplicationError("Keep the email subject on one line.")
        if not attachment:
            raise ApplicationError("Attach the resume before adding an email application.")
    else:
        public_link(job["url"])
    message_key = message_identity(recipient, subject, body) if recipient else ""

    def change(state):
        if job_key in state["queue"]:
            raise ApplicationError("This vacancy already has an application in the queue or history.")
        if message_key and any(item.get("message_key") == message_key for item in state["queue"].values()):
            raise ApplicationError("The same recipient, subject and message already exist in the queue or history.")
        existing = state["jobs"].get(job_key)
        if already_applied(existing):
            raise ApplicationError("The tracker already records an application for this vacancy.")
        digest = document_metadata(state, job_key, extension, attachment) if attachment else ""
        record = {
            "id": str(uuid4()), "job_url": job["url"], "title": job["title"], "company": job["company"],
            "channel": channel, "recipient": recipient, "evidence_url": evidence_url,
            "subject": subject.strip(), "body": body.strip(), "message_key": message_key,
            "attachment_sha256": digest,
            "attachment_format": extension, "status": "draft", "created_at": utcnow().isoformat(),
        }
        state["queue"][job_key] = record
        return job_key
    return store.mutate(change)


def review(store, key, action):
    def change(state):
        record = state["queue"][key]
        if action == "approve" and record["status"] == "draft":
            record.update(status="approved", approved_at=utcnow().isoformat())
        elif action == "remove" and record["status"] in {"draft", "approved"}:
            del state["queue"][key]
        else:
            raise ApplicationError("This application can no longer be changed.")
    store.mutate(change)


def manual_confirmation(store, key, receipt):
    receipt = receipt.strip()
    if not 5 <= len(receipt) <= 500:
        raise ApplicationError("Enter the employer's confirmation reference or a short receipt description.")

    def change(state):
        record = state["queue"][key]
        if record["channel"] != "manual" or record["status"] != "approved":
            raise ApplicationError("Approve this manual application before recording a receipt.")
        now = utcnow().isoformat()
        record.update(status="confirmed_manual", finished_at=now, receipt=receipt)
        job = state["jobs"].get(key)
        if job:
            job.update(status="Applied", applied_at=job.get("applied_at") or now, status_updated_at=now)
    store.mutate(change)


def attachment_payload(record, attachment):
    extension = record["attachment_format"]
    if not attachment or len(attachment) > 2_500_000 or sha256(attachment).hexdigest() != record["attachment_sha256"]:
        raise ApplicationError("Upload the exact resume reviewed and approved for this application.")
    return {
        "message": {
            "subject": record["subject"], "body": {"contentType": "Text", "content": record["body"]},
            "toRecipients": [{"emailAddress": {"address": record["recipient"]}}],
            "attachments": [{
                "@odata.type": "#microsoft.graph.fileAttachment", "name": f"Resume.{extension}",
                "contentType": MIME_TYPES[extension], "contentBytes": b64encode(attachment).decode("ascii"),
            }],
        },
        "saveToSentItems": True,
    }


def graph_send(token, payload, attempt):
    # A single POST. Transport retries and redirects are disabled.
    return httpx.post(
        GRAPH_ENDPOINT, json=payload, timeout=15, follow_redirects=False,
        headers={"Authorization": f"Bearer {token}", "client-request-id": attempt,
                 "return-client-request-id": "true"},
    )


def send_application(store, key, attachment, *, explicit_confirmation=False, live_enabled=False,
                     token="", dry_run=True, transport=graph_send):
    _, snapshot = store.read()
    record = snapshot["queue"][key]
    if record["status"] != "approved" or record["channel"] != "email":
        raise ApplicationError("Only approved email applications can be sent or tested.")
    payload = attachment_payload(record, attachment)
    if dry_run:
        return {"status": "dry_run", "attachment_bytes": len(attachment)}
    if not (explicit_confirmation and live_enabled and token and store.durable):
        raise ApplicationError("Live sending requires explicit confirmation, Microsoft authorization and durable storage.")
    now = utcnow()
    day = now.date().isoformat()
    attempt = str(uuid4())

    def reserve(state):
        current = state["queue"][key]
        if current["id"] != record["id"] or current["status"] != "approved":
            raise ApplicationError("This application was changed or already attempted.")
        if any(
            other_key != key and item.get("message_key") == current.get("message_key")
            and item["status"] not in {"draft", "approved"}
            for other_key, item in state["queue"].items()
        ):
            raise ApplicationError("The same email has already been attempted for another listing.")
        job = state["jobs"].get(key)
        if already_applied(job):
            raise ApplicationError("The vacancy is already recorded as applied in the tracker.")
        usage = state["usage"].setdefault(day, {})
        count = usage.get("send_attempts", 0)
        if count >= state["settings"]["daily_send_limit"]:
            raise ApplicationError("The daily sending limit has been reached.")
        usage["send_attempts"] = count + 1
        current.update(status="sending", attempted_at=now.isoformat(), attempt_id=attempt)

    store.mutate(reserve)
    outcome = {"status": "unconfirmed", "finished_at": utcnow().isoformat()}
    try:
        response = transport(token, payload, attempt)
        code = response.status_code
        outcome["http_status"] = code
        if code == 202:
            outcome["status"] = "accepted"
        elif 400 <= code < 500 and code != 408:
            outcome["status"] = "failed"
        try:
            outcome["graph_request_id"] = str(UUID(response.headers.get("request-id", "")))
        except (TypeError, ValueError):
            pass
    except Exception:
        # A response might have been lost after Graph accepted the message.
        pass

    def finish(state):
        current = state["queue"][key]
        if current.get("attempt_id") != attempt or current["status"] != "sending":
            raise ApplicationError("This delivery attempt has already been recorded.")
        current.update(outcome)

    store.mutate(finish)
    return outcome


def visible_status(record, now=None):
    if record["status"] == "sending":
        attempted = datetime.fromisoformat(record["attempted_at"])
        if (now or utcnow()) - attempted >= timedelta(seconds=PENDING_SECONDS):
            return "unconfirmed"
    return record["status"]


def record_sent_evidence(store, key, reference):
    reference = reference.strip()
    if not 5 <= len(reference) <= 500:
        raise ApplicationError("Provide a short reference taken from the message in Sent Items.")

    def change(state):
        item = state["queue"][key]
        if item["channel"] != "email" or visible_status(item) not in {"accepted", "unconfirmed"}:
            raise ApplicationError("This attempt is not ready for Sent Items reconciliation.")
        # Keep the Graph result distinct from the owner's observation.
        item["sent_items_evidence"] = reference
        item["sent_items_checked_at"] = utcnow().isoformat()

    store.mutate(change)


def reserve_ai(store):
    day = utcnow().date().isoformat()

    def change(state):
        counters = state["usage"].setdefault(day, {})
        count = counters.get("ai_attempts", 0)
        if count >= state["settings"]["daily_ai_limit"]:
            return False
        counters["ai_attempts"] = count + 1
        return True
    return store.mutate(change)


def record_ai(store, outcome):
    day = utcnow().date().isoformat()

    def change(state):
        counters = state["usage"].setdefault(day, {})
        key = "ai_" + outcome
        counters[key] = counters.get(key, 0) + 1
    store.mutate(change)


def microsoft_client(client_id):
    import msal

    return msal.PublicClientApplication(
        str(UUID(client_id)), authority="https://login.microsoftonline.com/consumers",
        exclude_scopes=["offline_access"], timeout=8,
    )


def start_microsoft(client):
    flow = client.initiate_device_flow(scopes=list(MAIL_SCOPE))
    if not flow.get("user_code") or not flow.get("device_code"):
        raise ApplicationError("Microsoft could not start account authorization.")
    return flow


def finish_microsoft(client, flow, expected_email):
    if time.time() >= flow.get("expires_at", 0):
        raise ApplicationError("The Microsoft code expired. Start a new connection.")
    result = client.acquire_token_by_device_flow(flow, exit_condition=lambda _: True)
    if result.get("error") in {"authorization_pending", "slow_down"}:
        return None
    claims = result.get("id_token_claims", {})
    username = claims.get("preferred_username") or claims.get("email") or claims.get("upn") or ""
    if "access_token" not in result:
        raise ApplicationError("Microsoft authorization did not complete. Start a new connection.")
    if username.casefold() != expected_email.strip().casefold() or claims.get("tid") != PERSONAL_TENANT:
        raise ApplicationError("Connect the personal Microsoft account configured by the owner.")
    if "mail.send" not in {scope.lower().rsplit("/", 1)[-1] for scope in result.get("scope", "").split()}:
        raise ApplicationError("Microsoft did not grant delegated Mail.Send permission.")
    ttl = int(result.get("expires_in", 0))
    if ttl <= 30:
        raise ApplicationError("Microsoft did not provide a usable access token.")
    return {"token": result["access_token"], "expires_at": time.time() + ttl - 20}
