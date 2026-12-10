"""SQLite tracker that upgrades the original local database in place."""

import os
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

DB = Path(os.environ.get("JOB_AGENT_DB", Path.home() / ".uae-job-agent" / "jobs.db"))
STATUSES = ("New", "Shortlisted", "Applied", "Interview", "Offer", "Rejected", "Skipped", "Withdrawn")
TRACKING_KEYS = {"gh_src", "gh_jid", "lever-source", "source", "ref", "gclid", "fbclid"}
PORTAL_SOURCES = {
    "linkedin.com": "LinkedIn",
    "naukrigulf.com": "Naukrigulf",
    "bayt.com": "Bayt",
    "indeed.com": "Indeed",
    "gulftalent.com": "GulfTalent",
    "jooble.org": "Jooble",
    "dubizzle.com": "dubizzle",
    "founditgulf.com": "foundit Gulf",
    "dubaicareers.ae": "Dubai Careers",
}
JOB_FIELDS = ("url", "title", "company", "location", "description", "source")


def listing_source(url, recorded=None):
    """Attribute manually saved links by hostname without contacting the portal."""
    if recorded not in (None, "", "Manual"):
        return recorded
    host = urlsplit(url.strip()).hostname or ""
    for domain, label in PORTAL_SOURCES.items():
        if host == domain or host.endswith("." + domain):
            return label
    return recorded or "Manual"


def canonical_url(url):
    value = urlsplit(url.strip())
    if value.scheme not in ("https", "http") or not value.hostname or value.username or value.password:
        raise ValueError("Enter a public HTTP or HTTPS job URL.")
    if any(character.isspace() or ord(character) < 32 for character in url.strip()):
        raise ValueError("Enter a public HTTP or HTTPS job URL.")
    host = value.hostname.casefold()
    port = value.port
    if ":" in host:
        host = f"[{host}]"
    if port and (value.scheme, port) not in {("http", 80), ("https", 443)}:
        host = f"{host}:{port}"
    if host in {"boards.greenhouse.io", "job-boards.greenhouse.io"}:
        host = "job-boards.greenhouse.io"
    query = [
        (key, val) for key, val in parse_qsl(value.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in TRACKING_KEYS
    ]
    # Embedded Greenhouse links and other career sites may identify the job by query.
    if "/jobs/" not in value.path:
        query.extend((key, val) for key, val in parse_qsl(value.query) if key == "gh_jid")
    path = value.path.rstrip("/")
    if host in {"jobs.lever.co", "jobs.eu.lever.co"} and path.endswith("/apply"):
        path = path.removesuffix("/apply")
    fragment = value.fragment if value.fragment.startswith(("/", "!/")) else ""
    return urlunsplit((value.scheme, host, path or "/", urlencode(sorted(query)), fragment))


@contextmanager
def connection():
    DB.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB, timeout=10)) as conn, conn:
        conn.row_factory = sqlite3.Row
        # Serialize first-run migrations and the lookup followed by an insert.
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                url TEXT PRIMARY KEY, title TEXT, company TEXT, location TEXT, description TEXT,
                status TEXT DEFAULT 'New', notes TEXT DEFAULT '', canonical TEXT, source TEXT,
                status_updated_at TEXT, applied_at TEXT
            )
        """)
        fields = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)")}
        for field in ("canonical", "source", "status_updated_at", "applied_at"):
            if field not in fields:
                conn.execute(f"ALTER TABLE jobs ADD COLUMN {field} TEXT")
        for row in conn.execute("SELECT url FROM jobs WHERE canonical IS NULL").fetchall():
            try:
                key = canonical_url(row["url"])
            except ValueError:
                key = row["url"]
            conn.execute("UPDATE jobs SET canonical = ? WHERE url = ?", (key, row["url"]))
        conn.execute("CREATE INDEX IF NOT EXISTS jobs_canonical_idx ON jobs(canonical)")
        yield conn


def save_many(records):
    counts = {"added": 0, "existing": 0}
    with connection() as conn:
        for job in records:
            key = canonical_url(job["url"])
            existing = conn.execute(
                "SELECT * FROM jobs WHERE canonical = ? ORDER BY (status = 'New'), rowid LIMIT 1", (key,)
            ).fetchone()
            data = {field: job.get(field, "") for field in JOB_FIELDS}
            if existing:
                data["url"] = existing["url"]
                if existing["source"] and not data["source"]:
                    data["source"] = existing["source"]
                conn.execute("""
                    UPDATE jobs SET title=:title, company=:company, location=:location,
                        description=:description, source=:source WHERE url=:url
                """, data)
                counts["existing"] += 1
            else:
                conn.execute("""
                    INSERT INTO jobs(url, title, company, location, description, source, canonical)
                    VALUES (:url, :title, :company, :location, :description, :source, :canonical)
                """, {**data, "canonical": key})
                counts["added"] += 1
    return counts


def save(job):
    return save_many([job])


def jobs():
    with connection() as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM jobs ORDER BY rowid DESC")]


def update(url, status, notes):
    if status not in STATUSES:
        raise ValueError("Unknown application status.")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with connection() as conn:
        conn.execute("""
            UPDATE jobs SET status = ?, notes = ?, status_updated_at = ?,
                applied_at = CASE WHEN ? = 'Applied' THEN COALESCE(applied_at, ?) ELSE applied_at END
            WHERE url = ?
        """, (status, notes, now, status, now, url))


def restore_missing(records):
    """Restore legacy tracker rows without overwriting local user edits."""
    with connection() as conn:
        for record in records:
            canonical = canonical_url(record["url"])
            if conn.execute("SELECT 1 FROM jobs WHERE canonical = ?", (canonical,)).fetchone():
                continue
            data = {field: record.get(field) for field in JOB_FIELDS}
            status = record.get("status")
            data.update(canonical=canonical, status=status if status in STATUSES else "New",
                        notes=record.get("notes", ""), applied_at=record.get("applied_at"),
                        status_updated_at=record.get("status_updated_at"))
            conn.execute("""
                INSERT INTO jobs(url, title, company, location, description, source, canonical,
                                status, notes, applied_at, status_updated_at)
                VALUES (:url, :title, :company, :location, :description, :source, :canonical,
                        :status, :notes, :applied_at, :status_updated_at)
            """, data)
