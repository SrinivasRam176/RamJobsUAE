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
import re
import secrets
import stat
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
from job_search import JOOBLE_SOURCE, JobSearchError, jooble_search
from phase2_store import CloudTracker, SQLiteWorkspace, StorageError, SupabaseWorkspace, encode, migrate_sqlite, restore_backup, sqlite_snapshot
from resume_studio import DEFAULT_MODEL, application_copy, evidence, render_docx, render_pdf, skill_labels, tailor
import tracker
from tracker_export import export_csv

LOGGER = logging.getLogger(__name__)
CONFIG_LOGGER = logging.getLogger("uvicorn.error.ramjobs.config")
RENDER_SETTINGS_FILE = Path("/etc/secrets/ramjobs-web.toml")
LOCAL_ORIGIN = "http://127.0.0.1:3000"
GOOGLE_CLIENT_ID = re.compile(r"[A-Za-z0-9_-]+\.apps\.googleusercontent\.com")
OWNER_EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
ORIGIN_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")

ROOT = Path(__file__).resolve().parent
SESSION_MAX_AGE = 8 * 3600
COOKIE = "ramjobs_web_session"
RENDERERS = {
    "pdf": ("application/pdf", render_pdf),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", render_docx),
}
STAGES = ("Shortlisted", "CV Ready", "Approved", "Applied", "Interview", "Rejected", "Offer")
FINAL_TRACKER = {"Applied", "Interview", "Rejected", "Offer", "Withdrawn"}


def load_web_settings():
    override = os.getenv("RAMJOBS_WEB_SETTINGS_FILE", "").strip()
    path = Path(override) if override else RENDER_SETTINGS_FILE
    source = "RAMJOBS_WEB_SETTINGS_FILE" if override else "/etc/secrets/ramjobs-web.toml"

    def result(exists, readable, parsed, reason, level=logging.WARNING):
        CONFIG_LOGGER.log(
            level, "Web settings file (%s): exists=%s readable=%s parsed=%s (%s).",
            source, exists, readable, parsed, reason,
        )

    try:
        if not stat.S_ISREG(path.stat().st_mode):
            result("yes", "no", "no", "expected a regular file")
            return {}
    except FileNotFoundError:
        result("no", "no", "no", "file missing")
        return {}
    except (OSError, ValueError):
        result("unknown", "no", "no", "could not inspect file")
        return {}

    try:
        contents = path.read_bytes()
    except OSError:
        result("yes", "no", "no", "could not read file as the web process")
        return {}
    try:
        data = tomllib.loads(contents.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError):
        result("yes", "yes", "no", "invalid UTF-8 or TOML")
        return {}
    result("yes", "yes", "yes", "loaded", logging.INFO)
    return data


def valid_web_origin(value):
    if not isinstance(value, str) or any(char.isspace() or ord(char) < 32 for char in value):
        return False
    try:
        origin = urlsplit(value)
        return (
            origin.scheme == "https" and bool(origin.hostname)
            and all(ORIGIN_LABEL.fullmatch(label) for label in origin.hostname.split(".")) and origin.port != 0
            and not origin.path and origin.username is None and origin.password is None
            and not any(char in value for char in "?#\\") and not origin.netloc.endswith(":")
        )
    except ValueError:
        return False


def populated_text(value):
    return (
        isinstance(value, str) and bool(value.strip()) and value == value.strip()
        and not value.upper().startswith(("YOUR_", "REPLACE_ME", "CHANGEME"))
        and not any(char.isspace() or ord(char) < 32 for char in value)
    )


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
    origin: str = LOCAL_ORIGIN
    local_only: bool = False
    owner_email: str = ""
    google_id: str = field(default="", repr=False)
    google_secret: str = field(default="", repr=False)
    session_secret: str = field(default="", repr=False)
    gemini_key: str = field(default="", repr=False)
    jooble_key: str = field(default="", repr=False)
    gemini_model: str = DEFAULT_MODEL
    microsoft_id: str = ""
    microsoft_email: str = ""
    live_enabled: bool = False
    supabase: dict = field(default_factory=dict, repr=False)
    autofill: dict = field(default_factory=dict)
    dist: Path = ROOT / "web" / "dist"

    @classmethod
    def environment(cls):
        data = load_web_settings()

        def table(name):
            value = data.get(name, {})
            if not isinstance(value, dict):
                CONFIG_LOGGER.warning("Invalid web configuration table: %s.", name)
                return {}
            return value

        def text(value):
            return value if isinstance(value, str) else ""

        server = table("web")
        google = table("google")
        microsoft = table("microsoft")
        local_only = os.getenv("RAMJOBS_WEB_LOCAL_ONLY") == "1" and os.getenv("RENDER") != "true"
        origin_override = os.getenv("RAMJOBS_WEB_ORIGIN", "")
        origin = origin_override or text(server.get("origin"))
        config = cls(
            origin=origin.removesuffix("/") or (LOCAL_ORIGIN if local_only else ""),
            local_only=local_only,
            owner_email=text(server.get("owner_email")).strip().casefold(),
            google_id=text(google.get("client_id")), google_secret=text(google.get("client_secret")),
            session_secret=text(server.get("session_secret")), gemini_key=text(data.get("GEMINI_API_KEY")),
            gemini_model=text(data.get("GEMINI_MODEL")) or DEFAULT_MODEL,
            jooble_key=(os.getenv("JOOBLE_API_KEY") or text(data.get("JOOBLE_API_KEY"))).strip(),
            microsoft_id=text(microsoft.get("client_id")), microsoft_email=text(microsoft.get("account_email")),
            live_enabled=data.get("ENABLE_LIVE_MAIL") is True, supabase=data.get("supabase", {}),
            autofill=table("permitted_autofill"),
        )
        missing, invalid = config.google_configuration_issues()
        if origin_override and "web.origin" in invalid:
            invalid[invalid.index("web.origin")] = "RAMJOBS_WEB_ORIGIN"
        if missing and not local_only:
            CONFIG_LOGGER.warning("Google OAuth missing configuration fields: %s.", ", ".join(missing))
        if invalid and not local_only:
            CONFIG_LOGGER.warning("Google OAuth invalid configuration fields: %s.", ", ".join(invalid))
        if not missing and not invalid:
            CONFIG_LOGGER.info("Google OAuth local configuration validation passed.")
        return config

    def google_configuration_issues(self):
        checks = (
            ("web.origin", self.origin, valid_web_origin),
            ("web.owner_email", self.owner_email,
             lambda value: populated_text(value) and OWNER_EMAIL.fullmatch(value)),
            ("web.session_secret", self.session_secret, lambda value: populated_text(value) and len(value) >= 32),
            ("google.client_id", self.google_id,
             lambda value: populated_text(value) and GOOGLE_CLIENT_ID.fullmatch(value)),
            ("google.client_secret", self.google_secret, populated_text),
        )
        missing = [name for name, value, _ in checks if isinstance(value, str) and not value.strip()]
        invalid = [name for name, value, check in checks if name not in missing and not check(value)]
        return missing, invalid

    @property
    def configured(self):
        return not any(self.google_configuration_issues())


class ProfileInput(BaseModel):
    cv: str = Field(max_length=MAX_TEXT)
    roles: str = Field(default="", max_length=200)


class DiscoveryInput(BaseModel):
    feeds: list[str] = Field(default_factory=list, max_length=3)
    provider: str = Field(default="", max_length=80)
    board: str = Field(default="", max_length=80)
    employer: str = Field(default="", max_length=150)
    uae_only: bool = True


class JobSearchInput(BaseModel):
    keywords: str = Field(min_length=1, max_length=100)
    location: str = Field(default="United Arab Emirates", max_length=30)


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


def source_health(saved):
    """Include unchecked verified sources and keep results from custom boards."""
    results = {
        f"{company}|{provider}": {"company": company, "provider": provider}
        for provider, _, company in verified_sources().values()
    }
    for source in saved.values():
        results[f"{source['company']}|{source['provider']}"] = source
    return list(results.values())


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
        job["source"] = tracker.listing_source(job["url"], job.get("source"))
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
    try:
        local_origin = urlsplit(config.origin) if config.local_only else None
    except ValueError:
        local_origin = None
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
        local = (local_origin and local_origin.hostname in {"127.0.0.1", "::1", "localhost"}
                 and request.url.netloc == local_origin.netloc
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
                "gemini": bool(config.gemini_key), "jooble": bool(config.jooble_key), "microsoft_configured": bool(config.microsoft_id and config.microsoft_email),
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
                "activity": list(reversed(activity[-12:])), "sources": source_health(ui.get("sources", {})),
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

    @app.post("/api/discover/jooble")
    def search_jooble(request: Request, options: JobSearchInput):
        viewer(request)
        if not config.jooble_key:
            raise ApplicationError("Add a Jooble API key to the service settings to import search results.")
        keywords = " ".join(options.keywords.split())
        if not keywords or "@" in keywords or "://" in keywords:
            raise ApplicationError("Enter role keywords only.")
        if options.location not in {
            "United Arab Emirates", "Dubai", "Abu Dhabi", "Sharjah", "Ajman",
            "Fujairah", "Ras Al Khaimah", "Umm Al Quwain", "Al Ain",
        }:
            raise ApplicationError("Choose a UAE search location.")
        try:
            records = jooble_search(config.jooble_key, keywords, options.location)
        except JobSearchError as exc:
            raise ApplicationError(str(exc)) from None
        with workspace() as (data, jobs):
            counts = jobs.save_many(records) if records else {"added": 0, "existing": 0}
            if records:
                data.mutate(lambda state: add_activity(state, "Vacancies refreshed", len(records)))
        return {"results": len(records), "source": JOOBLE_SOURCE, **counts}

    @app.post("/api/job/manual", status_code=201)
    def add_job(request: Request, payload: ManualJob):
        viewer(request)
        try:
            tracker.canonical_url(payload.url)
        except ValueError:
            raise ApplicationError("Provide a valid employer vacancy URL.") from None
        with workspace() as (_, jobs):
            return jobs.save({**payload.model_dump(), "source": tracker.listing_source(payload.url)})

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
                candidates, _ = evidence(current.cv, job.get("description") or "", job_title=job["title"])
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
