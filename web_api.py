"""Same-origin companion web app. The deployed Streamlit entry point stays independent."""

from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import secrets
import threading
import time
import tomllib
from urllib.parse import urlsplit

from authlib.integrations.starlette_client import OAuth
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware
from starlette.staticfiles import StaticFiles

from application_engine import (
    ApplicationError, document_metadata, enqueue, finish_microsoft, manual_confirmation, microsoft_client,
    record_ai, record_sent_evidence, reserve_ai, review, send_application, start_microsoft, utcnow, visible_status,
)
from auth_config import GOOGLE_METADATA_URL
from autofill import adapter
from cv_parser import MAX_BYTES, MAX_TEXT, parse_cv
from discovery import collect
from employer_registry import employers, verified_sources
from engine import explain_match, is_uae, listing_details, passes_filters
from phase2_store import CloudTracker, SQLiteWorkspace, StorageError, SupabaseWorkspace, encode, migrate_sqlite, restore_backup, sqlite_snapshot
from resume_studio import DEFAULT_MODEL, application_copy, evidence, render_docx, render_pdf, skill_labels, tailor
import tracker
from tracker_export import export_csv

LOGGER = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parent
SESSION_MAX_AGE = 8 * 3600
COOKIE = "ramjobs_web_session"
RENDERERS = {
    "pdf": ("application/pdf", render_pdf),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", render_docx),
}
STAGES = ("Shortlisted", "CV Ready", "Approved", "Applied", "Interview", "Rejected", "Offer")
FINAL_TRACKER = {"Applied", "Interview", "Rejected", "Offer", "Withdrawn"}


@dataclass
class WebSession:
    name: str
    email: str
    expires: float = field(default_factory=lambda: time.monotonic() + SESSION_MAX_AGE)
    cv: str = ""
    roles: str = ""
    drafts: dict = field(default_factory=dict)
    attachments: dict = field(default_factory=dict)
    microsoft_flow: dict | None = None
    microsoft_client: object = None
    microsoft_token: dict = field(default_factory=dict)


@dataclass
class Configuration:
    origin: str = "http://127.0.0.1:3000"
    local_only: bool = False
    owner_email: str = ""
    google_id: str = ""
    google_secret: str = ""
    session_secret: str = ""
    gemini_key: str = ""
    gemini_model: str = DEFAULT_MODEL
    microsoft_id: str = ""
    microsoft_email: str = ""
    live_enabled: bool = False
    supabase: dict = field(default_factory=dict)
    autofill: dict = field(default_factory=dict)
    dist: Path = ROOT / "web" / "dist"

    @classmethod
    def environment(cls):
        config_path = os.getenv("RAMJOBS_WEB_SETTINGS_FILE")
        data = {}
        if config_path:
            with open(config_path, "rb") as settings:
                data = tomllib.load(settings)
        server = data.get("web", {})
        google = data.get("google", {})
        microsoft = data.get("microsoft", {})
        return cls(
            origin=os.getenv("RAMJOBS_WEB_ORIGIN", server.get("origin", "http://127.0.0.1:3000")).rstrip("/"),
            local_only=os.getenv("RAMJOBS_WEB_LOCAL_ONLY") == "1",
            owner_email=server.get("owner_email", "").strip().casefold(),
            google_id=google.get("client_id", ""), google_secret=google.get("client_secret", ""),
            session_secret=server.get("session_secret", ""), gemini_key=data.get("GEMINI_API_KEY", ""),
            gemini_model=data.get("GEMINI_MODEL", DEFAULT_MODEL),
            microsoft_id=microsoft.get("client_id", ""), microsoft_email=microsoft.get("account_email", ""),
            live_enabled=data.get("ENABLE_LIVE_MAIL") is True, supabase=data.get("supabase", {}),
            autofill=data.get("permitted_autofill", {}),
        )

    @property
    def configured(self):
        origin = urlsplit(self.origin)
        return bool(
            origin.scheme == "https" and origin.hostname and not origin.path and not origin.query
            and not origin.fragment and not origin.username and not origin.password
            and self.owner_email and self.google_id and self.google_secret and len(self.session_secret) >= 32
        )


class ProfileInput(BaseModel):
    cv: str = Field(max_length=MAX_TEXT)
    roles: str = Field(default="", max_length=200)


class DiscoveryInput(BaseModel):
    feeds: list[str] = Field(default_factory=list, max_length=3)
    provider: str = Field(default="", max_length=80)
    board: str = Field(default="", max_length=80)
    employer: str = Field(default="", max_length=150)
    uae_only: bool = True


class ManualJob(BaseModel):
    url: str = Field(max_length=2000)
    title: str = Field(min_length=1, max_length=250)
    company: str = Field(default="", max_length=150)
    location: str = Field(default="", max_length=150)
    description: str = Field(default="", max_length=MAX_TEXT)


class JobAction(BaseModel):
    url: str = Field(max_length=2000)
    action: str = Field(max_length=30)
    notes: str = Field(default="", max_length=4000)


class TailorInput(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=5)
    consent: bool = False


class QueueInput(BaseModel):
    url: str = Field(max_length=2000)
    recipient: str = Field(default="", max_length=254)
    evidence_url: str = Field(default="", max_length=1000)
    verified: bool = False
    subject: str = Field(default="", max_length=250)
    body: str = Field(default="", max_length=12000)
    format: str = Field(default="", max_length=5)


class QueueAction(BaseModel):
    action: str = Field(max_length=30)
    evidence: str = Field(default="", max_length=500)
    confirm: bool = False


class Limits(BaseModel):
    match_threshold: int = Field(ge=0, le=100)
    daily_send_limit: int = Field(ge=1, le=20)
    daily_ai_limit: int = Field(ge=0, le=20)


def ui_state(state):
    return state.setdefault("web", {"jobs": {}, "sources": {}, "activity": []})


def add_activity(state, title, count=1):
    entries = ui_state(state)["activity"]
    entries.append({"title": title, "count": count, "date": utcnow().isoformat()})
    del entries[:-60]


def years_seniority(title, details):
    text = title.casefold()
    if any(token in text for token in ("director", "vice president", "head of", "chief", "principal")):
        return "Leadership"
    if any(token in text for token in ("senior", "lead", "manager", "staff engineer")):
        return "Senior"
    if any(token in text for token in ("intern", "graduate", "junior", "entry level")):
        return "Entry level"
    years = details["years"]
    if years is None:
        return "Unspecified"
    return "Senior" if years >= 6 else "Entry level" if years <= 2 else "Mid level"


def tracker_stage(status, queued, document, profile):
    if status in FINAL_TRACKER:
        return status
    if queued and visible_status(queued) in {"accepted", "confirmed_manual"}:
        return "Applied"
    if queued and queued.get("approved_at"):
        return "Approved"
    if document:
        return "CV Ready"
    return profile.get("stage") or ("Shortlisted" if status == "Shortlisted" or queued else None)


def latest_event(job, queued, document, profile):
    candidates = [
        (profile.get("updated_at"), "Tracker updated"),
        (job.get("status_updated_at"), job.get("status") or "Tracker updated"),
    ]
    if document:
        candidates.append((document.get("created_at"), "Resume prepared"))
    if queued:
        candidates.extend([
            (queued.get("created_at"), "Added to review queue"),
            (queued.get("approved_at"), "Application approved"),
            (queued.get("attempted_at"), "Microsoft delivery attempted"),
            (queued.get("finished_at"), visible_status(queued).replace("_", " ").title()),
            (queued.get("sent_items_checked_at"), "Sent Items evidence recorded"),
        ])
    return sorted(({"date": stamp, "title": title} for stamp, title in candidates if stamp),
                  key=lambda item: item["date"], reverse=True)


def shaped_jobs(records, state, session, *, description=False):
    ui = state.get("web", {})
    catalog = {row["employer"].casefold(): row["sector"] for row in employers()}
    private_skills = set(skill_labels(session.cv))
    documents = {}
    for document in state["documents"].values():
        key = document["job_url"]
        if key not in documents or document["created_at"] > documents[key]["created_at"]:
            documents[key] = document
    for raw in records:
        job = dict(raw)
        key = tracker.canonical_url(job["url"])
        match = explain_match(session.cv, session.roles, {**job, "description": job.get("description") or ""})
        flags = ui.get("jobs", {}).get(key, {})
        queued = state["queue"].get(key)
        document = documents.get(key)
        details = listing_details(job.get("description") or "")
        job.update(
            key=key, match=match, details=details, is_uae=is_uae(job.get("location")),
            industry=catalog.get((job.get("company") or "").casefold(), "Unspecified"),
            seniority=years_seniority(job.get("title") or "", details),
            hidden=bool(flags.get("dismissed")), stage=tracker_stage(job.get("status"), queued, document, flags),
            timeline=latest_event(job, queued, document, flags),
            delivery=visible_status(queued) if queued else None,
        )
        if description:
            job["match"]["missing_skills"] = sorted(set(skill_labels(job.get("description") or "")) - private_skills)
        else:
            job.pop("description", None)
            job.pop("notes", None)
            job["match"] = {"score": match["score"]}
        yield job


def create_app(config=None, store=None, backend=None):
    config = config or Configuration.environment()
    sessions = {}
    sessions_lock = threading.Lock()
    cloud_lock = threading.Lock()
    cloud = None
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(SessionMiddleware, secret_key=config.session_secret or secrets.token_urlsafe(48),
                       session_cookie="ramjobs_web_oauth", max_age=600, same_site="lax",
                       https_only=config.origin.startswith("https://"))
    oauth = OAuth()
    oauth.register("google", client_id=config.google_id, client_secret=config.google_secret,
                   server_metadata_url=GOOGLE_METADATA_URL, client_kwargs={"scope": "openid email profile"})

    @contextmanager
    def workspace():
        nonlocal cloud
        if store:
            yield store, backend or CloudTracker(store)
        elif config.supabase:
            with cloud_lock:
                if cloud is None:
                    cloud = SupabaseWorkspace(config.supabase)
            yield cloud, CloudTracker(cloud)
        else:
            yield SQLiteWorkspace(), tracker

    def viewer(request):
        cached = getattr(request.state, "owner", None)
        if cached is not None:
            return cached
        local = (config.local_only and urlsplit(config.origin).hostname in {"127.0.0.1", "::1", "localhost"}
                 and request.url.netloc == urlsplit(config.origin).netloc
                 and request.client and request.client.host in {"127.0.0.1", "::1"})
        identity = "local-test" if local else request.cookies.get(COOKIE, "")
        with sessions_lock:
            for expired in [key for key, entry in sessions.items() if entry.expires <= time.monotonic()]:
                del sessions[expired]
            if local:
                return sessions.setdefault(identity, WebSession("Ram", "local-test@example.test"))
            session = sessions.get(identity)
        if session is None:
            raise HTTPException(401, "Sign in with the verified Google owner account.")
        return session

    def find_job(records, url):
        key = tracker.canonical_url(url)
        for job in records:
            if tracker.canonical_url(job["url"]) == key:
                return job
        raise HTTPException(404, "This vacancy is outside the saved workspace.")

    def draft_file(current, data, job_url, extension):
        draft = current.drafts.get(job_url)
        if not draft or extension not in RENDERERS:
            raise ApplicationError("Prepare a resume in AI Studio first.")
        mimetype, render = RENDERERS[extension]
        if extension not in draft["files"]:
            try:
                attachment = render(draft["result"])
            except (ValueError, RuntimeError):
                raise ApplicationError("This file could not be rendered. Try the other resume format.") from None
            data.mutate(lambda state: document_metadata(state, tracker.canonical_url(job_url), extension, attachment))
            draft["files"][extension] = attachment
        return mimetype, draft["files"][extension]

    @app.middleware("http")
    async def boundaries(request, call_next):
        path = request.url.path
        private = path.startswith(("/api/", "/auth/"))
        if private and request.method not in {"GET", "HEAD"} and request.headers.get("origin") != config.origin:
            return JSONResponse({"detail": "Open the dashboard on its configured address."}, status_code=403)
        if path.startswith("/api/"):
            try:
                request.state.owner = viewer(request)
            except HTTPException as exc:
                return JSONResponse({"detail": exc.detail}, status_code=exc.status_code,
                                    headers={"Cache-Control": "no-store"})
        length = request.headers.get("content-length")
        if private and request.headers.get("transfer-encoding"):
            return JSONResponse({"detail": "Use a bounded file upload."}, status_code=413)
        if length and (not length.isdecimal() or int(length) > MAX_BYTES + 65536):
            return JSONResponse({"detail": "The request exceeds the 5 MB upload limit."}, status_code=413)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
            "base-uri 'none'; object-src 'none'; form-action 'self'"
        )
        if private:
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        return JSONResponse({"detail": "Check the required fields and try again."}, status_code=422)

    @app.exception_handler(ApplicationError)
    @app.exception_handler(StorageError)
    async def known_error(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=503 if isinstance(exc, StorageError) else 400)

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.get("/auth/google")
    async def login(request: Request):
        if not config.configured:
            return RedirectResponse("/?auth=setup", status_code=303)
        try:
            return await oauth.google.authorize_redirect(
                request, config.origin + "/auth/google/callback", prompt="select_account",
            )
        except Exception:
            LOGGER.warning("Google authorization could not start.")
            return RedirectResponse("/?auth=failed", status_code=303)

    @app.get("/auth/google/callback")
    async def login_callback(request: Request):
        if not config.configured:
            return RedirectResponse("/?auth=setup", status_code=303)
        try:
            token = await oauth.google.authorize_access_token(request)
            claims = token.get("userinfo") or {}
            email = str(claims.get("email", "")).casefold()
            if claims.get("email_verified") is not True or email != config.owner_email:
                return RedirectResponse("/?auth=owner", status_code=303)
        except Exception:
            LOGGER.warning("Google authorization callback failed.")
            return RedirectResponse("/?auth=failed", status_code=303)
        key = secrets.token_urlsafe(32)
        entry = WebSession(str(claims.get("given_name") or "there")[:64], email)
        with sessions_lock:
            sessions.pop(request.cookies.get(COOKIE), None)
            for expired in [key for key, entry in sessions.items() if entry.expires <= time.monotonic()]:
                del sessions[expired]
            if len(sessions) >= 16:
                sessions.pop(next(iter(sessions)))
            sessions[key] = entry
        request.session.clear()
        response = RedirectResponse("/", status_code=303)
        response.set_cookie(COOKIE, key, max_age=SESSION_MAX_AGE, httponly=True, secure=True, samesite="lax")
        return response

    @app.post("/auth/logout")
    def logout(request: Request):
        with sessions_lock:
            sessions.pop(request.cookies.get(COOKIE), None)
            if config.local_only:
                sessions.pop("local-test", None)
        request.session.clear()
        response = Response(status_code=204)
        response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="lax")
        return response

    @app.get("/api/session")
    def session_info(request: Request):
        current = viewer(request)
        return {"name": current.name, "email": current.email, "cv": current.cv, "roles": current.roles,
                "gemini": bool(config.gemini_key), "microsoft_configured": bool(config.microsoft_id and config.microsoft_email),
                "microsoft_connected": current.microsoft_token.get("expires_at", 0) > time.time(),
                "live_enabled": bool(config.live_enabled and ((store and store.durable) or config.supabase))}

    @app.get("/api/dashboard")
    def dashboard(request: Request):
        current = viewer(request)
        with workspace() as (data, jobs):
            _, state = data.read()
            records = list(shaped_jobs(jobs.jobs(), state, current))
            ui = state.get("web", {})
            usage = state["usage"]
            today = utcnow().date()
            days = [today - timedelta(days=offset) for offset in range(6, -1, -1)]
            activity = ui.get("activity", [])
            document_days = Counter(item["created_at"][:10] for item in state["documents"].values())
            return {
                "stats": {
                    "jobs": len(records), "eligible": sum(job["details"]["eligibility"] == "Explicitly open" for job in records),
                    "matches": sum(job["match"]["score"] >= max(70, state["settings"]["match_threshold"]) for job in records),
                    "resumes": len(state["documents"]),
                    "applications": sum(job["stage"] in {"Applied", "Interview", "Rejected", "Offer"} and
                                        job["delivery"] not in {"failed", "unconfirmed"} for job in records),
                    "interviews": sum(job["stage"] == "Interview" for job in records),
                },
                "recommendations": sorted(
                    (job for job in records if not job["hidden"] and not job["stage"] and job["is_uae"]),
                    key=lambda job: (job["details"]["eligibility"] == "Restricted", -job["match"]["score"]),
                )[:4],
                "recent": sorted(
                    (job for job in records if job["stage"] or job["delivery"]),
                    key=lambda job: job["timeline"][0]["date"] if job["timeline"] else "", reverse=True,
                )[:5],
                "days": [
                    {"day": day.strftime("%a"), "date": day.isoformat(),
                     "discovery": sum(item["count"] for item in activity
                                      if item["title"] == "Vacancies refreshed" and item["date"][:10] == day.isoformat()),
                     "resumes": document_days[day.isoformat()],
                     "applications": usage.get(day.isoformat(), {}).get("send_attempts", 0)}
                    for day in days
                ],
                "activity": list(reversed(activity[-12:])), "sources": list(ui.get("sources", {}).values()),
                "settings": state["settings"], "usage": usage.get(today.isoformat(), {}), "durable": data.durable,
            }

    @app.get("/api/sources")
    def sources(request: Request):
        viewer(request)
        return {"feeds": list(verified_sources()), "employers": employers()}

    @app.get("/api/jobs")
    def vacancies(request: Request, q: str = "", location: str = "", seniority: str = "", industry: str = "",
                  source: str = "", eligibility: str = "", salary: int = 0, years: int = -1,
                  stage: str = "", listing: str = "active", page: int = 1):
        current = viewer(request)
        with workspace() as (data, jobs):
            _, state = data.read()
            records = list(shaped_jobs(jobs.jobs(), state, current))
        visible = []
        for job in records:
            if listing == "active" and job["hidden"] or listing == "dismissed" and not job["hidden"]:
                continue
            if listing == "tracker" and not job["stage"] and not job["delivery"]:
                continue
            if q and q.casefold() not in f"{job['title']} {job['company']} {job['location']}".casefold():
                continue
            if any(value and value != job[key] for value, key in (
                (seniority, "seniority"), (industry, "industry"), (source, "source"), (stage, "stage"),
            )):
                continue
            if not passes_filters(job, job["details"], location=location, years=years if years >= 0 else None,
                                  minimum_salary=salary or None, eligibility=eligibility or "Any",
                                  include_unknown=False):
                continue
            visible.append(job)
        visible.sort(key=lambda job: (-job["match"]["score"], job["details"]["eligibility"] == "Restricted"))
        page_size = 14 if listing == "tracker" else 9
        page = max(1, min(page, (len(visible) + page_size - 1) // page_size or 1))
        return {"items": visible[(page - 1) * page_size: page * page_size],
                "total": len(visible), "page": page, "page_size": page_size,
                "filters": {field: sorted({job.get(field) or "Unspecified" for job in records})
                            for field in ("industry", "seniority", "source")}}

    @app.get("/api/job")
    def job_details(request: Request, url: str):
        current = viewer(request)
        with workspace() as (data, jobs):
            _, state = data.read()
            job = find_job(jobs.jobs(), url)
            return next(shaped_jobs([job], state, current, description=True))

    @app.post("/api/discover")
    def refresh(request: Request, options: DiscoveryInput):
        viewer(request)
        verified = verified_sources()
        if options.provider:
            sources = [(options.provider, options.board, options.employer or options.board)]
        else:
            if not options.feeds or any(feed not in verified for feed in options.feeds):
                raise ApplicationError("Choose up to three verified recruitment feeds.")
            sources = [verified[feed] for feed in dict.fromkeys(options.feeds)]
        records, reports = collect(sources, options.uae_only)
        with workspace() as (data, jobs):
            counts = jobs.save_many(records) if records else {"added": 0, "existing": 0}

            def mark(state):
                ui = ui_state(state)
                for report in reports:
                    ui["sources"][f"{report['company']}|{report['provider']}"] = {
                        **report, "date": utcnow().isoformat(),
                    }
                if records:
                    add_activity(state, "Vacancies refreshed", len(records))

            data.mutate(mark)
        return {"reports": reports, **counts}

    @app.post("/api/job/manual", status_code=201)
    def add_job(request: Request, payload: ManualJob):
        viewer(request)
        try:
            tracker.canonical_url(payload.url)
        except ValueError:
            raise ApplicationError("Provide a valid employer vacancy URL.") from None
        with workspace() as (_, jobs):
            return jobs.save({**payload.model_dump(), "source": "Manual"})

    @app.post("/api/job/action")
    def job_action(request: Request, payload: JobAction):
        viewer(request)
        with workspace() as (data, jobs):
            job = find_job(jobs.jobs(), payload.url)
            key = tracker.canonical_url(job["url"])

            def change(state):
                flags = ui_state(state)["jobs"].setdefault(key, {})
                if payload.action in {"dismiss", "restore"}:
                    flags["dismissed"] = payload.action == "dismiss"
                elif payload.action == "shortlist":
                    flags["stage"] = "Shortlisted"
                    flags["dismissed"] = False
                else:
                    add_activity(state, f"{payload.action} recorded")
                flags["updated_at"] = utcnow().isoformat()

            if payload.action in {"Interview", "Rejected", "Offer"}:
                _, state = data.read()
                queued = state["queue"].get(key) or {}
                if job.get("status") not in FINAL_TRACKER and visible_status({"status": "draft", **queued}) not in {
                    "accepted", "confirmed_manual",
                }:
                    raise ApplicationError("Record application evidence before updating its outcome.")
                jobs.update(job["url"], payload.action, payload.notes)
            elif payload.action not in {"dismiss", "restore", "shortlist", "notes"}:
                raise ApplicationError("This tracker action is unavailable.")
            elif payload.action == "notes":
                jobs.update(job["url"], job.get("status") or "New", payload.notes)
            data.mutate(change)
        return {"ok": True}

    @app.put("/api/profile")
    def update_profile(request: Request, payload: ProfileInput):
        current = viewer(request)
        if current.cv != payload.cv:
            current.drafts.clear()
        current.cv = payload.cv
        current.roles = payload.roles
        return {"ok": True}

    @app.post("/api/cv")
    def cv_upload(request: Request, file: UploadFile = File()):
        current = viewer(request)
        try:
            contents = file.file.read(MAX_BYTES + 1)
            current.cv = parse_cv(file.filename or "", contents)
        except Exception:
            raise ApplicationError("Could not extract text. Try an unlocked PDF, DOCX or pasted text.") from None
        current.drafts.clear()
        return {"cv": current.cv}

    @app.post("/api/tailor")
    def generate(request: Request, payload: TailorInput):
        current = viewer(request)
        if not current.cv.strip():
            raise ApplicationError("Upload or paste your master CV in AI Studio.")
        results = []
        with workspace() as (data, jobs):
            records = jobs.jobs()
            vacancies = [find_job(records, url) for url in dict.fromkeys(payload.urls)]
            _, state = data.read()
            threshold = state["settings"]["match_threshold"]
            if any(explain_match(current.cv, current.roles, job)["score"] < threshold for job in vacancies):
                raise ApplicationError("A vacancy is below the current match threshold. Adjust it in Profile.")
            for job in vacancies:
                candidates, _ = evidence(current.cv, job.get("description") or "")
                allowed = bool(payload.consent and config.gemini_key and candidates and reserve_ai(data))
                result = tailor(current.cv, job, consent=allowed, api_key=config.gemini_key, model=config.gemini_model)
                if allowed:
                    record_ai(data, result["ai_outcome"])
                subject, letter, email = application_copy(job, result)
                current.drafts.pop(job["url"], None)
                current.drafts[job["url"]] = {"result": result, "files": {}}
                results.append({"url": job["url"], "title": job["title"], "company": job["company"], "result": result,
                                "subject": subject, "letter": letter, "email": email})
            while len(current.drafts) > 5:
                current.drafts.pop(next(iter(current.drafts)))
            data.mutate(lambda state: add_activity(state, "Resume drafts prepared", len(results)))
        return {"drafts": results}

    @app.post("/api/document")
    def download(request: Request, options: QueueInput):
        current = viewer(request)
        with workspace() as (data, _):
            mime, contents = draft_file(current, data, options.url, options.format)
        return Response(contents, media_type=mime,
                        headers={"Content-Disposition": f'attachment; filename="Resume.{options.format}"'})

    @app.get("/api/queue")
    def read_queue(request: Request):
        current = viewer(request)
        with workspace() as (data, _):
            _, state = data.read()
        return {"items": [
            {**item, "key": key, "display_status": visible_status(item),
             "attachment_available": key in current.attachments}
            for key, item in reversed(list(state["queue"].items()))
        ]}

    @app.post("/api/queue", status_code=201)
    def add_queue(request: Request, payload: QueueInput):
        current = viewer(request)
        with workspace() as (data, jobs):
            records = jobs.jobs()
            job = find_job(records, payload.url)
            values = payload.model_dump(exclude={"url", "format"})
            document = b""
            if payload.format:
                _, document = draft_file(current, data, job["url"], payload.format)
            key = enqueue(data, job, **values, extension=payload.format, attachment=document)
            try:
                data.mutate(lambda state: add_activity(state, "Application queued for review"))
            except StorageError:
                LOGGER.warning("Could not append the nonessential queue notification.")
            if document:
                current.attachments[key] = document
                while len(current.attachments) > 8:
                    current.attachments.pop(next(iter(current.attachments)))
        return {"key": key}

    @app.post("/api/queue/file")
    def attach(request: Request, key: str, file: UploadFile = File()):
        current = viewer(request)
        contents = file.file.read(2_500_001)
        with workspace() as (data, _):
            _, state = data.read()
            item = state["queue"].get(key)
        if not item or not item.get("attachment_sha256") or len(contents) > 2_500_000 or (
            sha256(contents).hexdigest() != item["attachment_sha256"]
        ):
            raise ApplicationError("Upload the exact reviewed resume to continue.")
        current.attachments[key] = contents
        while len(current.attachments) > 8:
            current.attachments.pop(next(iter(current.attachments)))
        return {"ok": True}

    @app.get("/api/queue/file")
    def read_attachment(request: Request, key: str):
        current = viewer(request)
        with workspace() as (data, _):
            _, state = data.read()
            item = state["queue"].get(key) or {}
        contents = current.attachments.get(key)
        extension = item.get("attachment_format", "")
        if not contents or extension not in RENDERERS or sha256(contents).hexdigest() != item.get("attachment_sha256"):
            raise ApplicationError("Reattach the exact reviewed resume to preview it.")
        return Response(contents, media_type=RENDERERS[extension][0],
                        headers={"Content-Disposition": f'attachment; filename="Resume.{extension}"'})

    @app.post("/api/queue/action")
    def review_queue(request: Request, key: str, payload: QueueAction):
        current = viewer(request)
        with workspace() as (data, jobs):
            try:
                if payload.action in {"approve", "remove"}:
                    review(data, key, payload.action)
                    if payload.action == "remove":
                        current.attachments.pop(key, None)
                elif payload.action == "receipt":
                    manual_confirmation(data, key, payload.evidence)
                    if jobs is tracker:
                        _, state = data.read()
                        job = find_job(jobs.jobs(), state["queue"][key]["job_url"])
                        jobs.update(job["url"], "Applied", job.get("notes") or "")
                elif payload.action == "sent-evidence":
                    record_sent_evidence(data, key, payload.evidence)
                elif payload.action in {"dry-run", "send"}:
                    token = current.microsoft_token
                    return send_application(
                        data, key, current.attachments.get(key), dry_run=payload.action == "dry-run",
                        token=token.get("token", "") if token.get("expires_at", 0) > time.time() else "",
                        explicit_confirmation=payload.confirm, live_enabled=config.live_enabled,
                    )
                else:
                    raise ApplicationError("This review action is unavailable.")
            except KeyError:
                raise HTTPException(404, "The application has moved or was removed.") from None
        return {"ok": True}

    @app.put("/api/settings")
    def save_settings(request: Request, payload: Limits):
        viewer(request)
        with workspace() as (data, _):
            data.mutate(lambda state: state["settings"].update(payload.model_dump()))
        return {"ok": True}

    @app.get("/api/tracker.csv")
    def csv_backup(request: Request):
        viewer(request)
        with workspace() as (_, jobs):
            return Response(export_csv(jobs.jobs()), media_type="text/csv",
                            headers={"Content-Disposition": 'attachment; filename="ramjobs-tracker.csv"'})

    @app.get("/api/backup")
    def backup(request: Request):
        viewer(request)
        with workspace() as (data, _):
            state = data.read()[1] if data.durable else sqlite_snapshot(data)
        return Response('{"version":1,"workspace":'+encode(state)+'}', media_type="application/json",
                        headers={"Content-Disposition": 'attachment; filename="ramjobs-workspace.json"'})

    @app.post("/api/backup")
    def restore(request: Request, file: UploadFile = File()):
        viewer(request)
        with workspace() as (data, _):
            count = restore_backup(data, file.file.read(MAX_BYTES + 1))
        return {"jobs": count}

    @app.post("/api/migrate")
    def migrate(request: Request):
        viewer(request)
        with workspace() as (data, _):
            if not data.durable:
                raise ApplicationError("Configure Supabase before importing local SQLite data.")
            return {"jobs": migrate_sqlite(data)}

    @app.get("/api/autofill")
    def browser_assistance(request: Request):
        viewer(request)
        settings = config.autofill
        if not settings:
            return {"enabled": False}
        try:
            return {"enabled": True, "script": adapter(
                settings["form_url"], settings["permission_url"], settings["selectors"],
            ), "permission": settings["permission_url"]}
        except (KeyError, ApplicationError):
            raise ApplicationError("Check the permitted autofill adapter settings.") from None

    @app.post("/api/microsoft/{action}")
    def microsoft(request: Request, action: str):
        current = viewer(request)
        if action == "disconnect":
            current.microsoft_token.clear()
            current.microsoft_flow = None
            current.microsoft_client = None
            return {"connected": False}
        if not config.microsoft_id or not config.microsoft_email:
            raise ApplicationError("Configure a personal Microsoft public client and mailbox.")
        try:
            if action == "connect":
                current.microsoft_client = microsoft_client(config.microsoft_id)
                current.microsoft_flow = start_microsoft(current.microsoft_client)
                return {"code": current.microsoft_flow["user_code"], "connected": False}
            if action != "finish" or not current.microsoft_flow:
                raise ApplicationError("Start the Microsoft connection first.")
            token = finish_microsoft(current.microsoft_client, current.microsoft_flow, config.microsoft_email)
            if token is None:
                return {"connected": False}
            current.microsoft_token = token
            current.microsoft_flow = None
            current.microsoft_client = None
            return {"connected": True}
        except ApplicationError:
            raise
        except Exception:
            raise ApplicationError("Microsoft authorization could not complete.") from None

    if config.dist.is_dir():
        app.mount("/", StaticFiles(directory=config.dist, html=True), name="frontend")
    return app


app = create_app()
