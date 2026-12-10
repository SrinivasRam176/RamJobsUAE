"""Versioned workspace storage with atomic updates on SQLite or Supabase."""

from contextlib import closing
from copy import deepcopy
import json
import re
import sqlite3
from threading import Lock
from urllib.parse import urlsplit
from uuid import UUID

import httpx

import tracker

MAX_WORKSPACE_BYTES = 4 * 1024 * 1024
DEFAULT_SETTINGS = {"match_threshold": 0, "daily_send_limit": 3, "daily_ai_limit": 5}


class StorageError(RuntimeError):
    pass


def empty_workspace():
    return {"jobs": {}, "queue": {}, "documents": {}, "usage": {}, "settings": DEFAULT_SETTINGS.copy()}


def encode(data):
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    if len(payload.encode()) > MAX_WORKSPACE_BYTES:
        raise StorageError("The workspace has reached its storage limit. Export a backup.")
    return payload


class Workspace:
    durable = False

    def mutate(self, change):
        for _ in range(5):
            revision, state = self.read()
            result = change(state)
            if self.compare_and_swap(revision, state):
                return deepcopy(result)
        raise StorageError("The workspace changed in another session. Please reload and try again.")


class SQLiteWorkspace(Workspace):
    def __init__(self, path=None):
        self.path = path or tracker.DB

    def connect(self):
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=10)
        try:
            with conn:
                conn.execute("""CREATE TABLE IF NOT EXISTS phase2_workspace (
                    id INTEGER PRIMARY KEY CHECK (id=1), revision INTEGER NOT NULL, payload TEXT NOT NULL
                )""")
                conn.execute("INSERT OR IGNORE INTO phase2_workspace VALUES (1, 0, ?)", (encode(empty_workspace()),))
        except Exception:
            conn.close()
            raise
        return conn

    def read(self):
        try:
            with closing(self.connect()) as conn:
                revision, payload = conn.execute("SELECT revision, payload FROM phase2_workspace WHERE id=1").fetchone()
                return revision, json.loads(payload)
        except sqlite3.Error:
            raise StorageError("Could not read the SQLite workspace.") from None

    def compare_and_swap(self, revision, data):
        try:
            with closing(self.connect()) as conn, conn:
                cursor = conn.execute(
                    "UPDATE phase2_workspace SET revision=revision+1, payload=? WHERE id=1 AND revision=?",
                    (encode(data), revision),
                )
                return cursor.rowcount == 1
        except sqlite3.Error:
            raise StorageError("Could not update the SQLite workspace.") from None


class SupabaseWorkspace(Workspace):
    """REST access as a dedicated authenticated owner, with no service-role key."""

    durable = True

    def __init__(self, settings, client=None):
        try:
            url = urlsplit(settings["url"])
            if (url.scheme != "https" or not re.fullmatch(r"[a-z0-9-]+\.supabase\.co", url.netloc)
                    or url.path not in {"", "/"} or url.query or url.fragment):
                raise ValueError
            self.url = f"https://{url.netloc}"
            self.owner = str(UUID(settings["owner_id"]))
            self.key = settings["publishable_key"]
            if not self.key.startswith("sb_publishable_"):
                raise ValueError
            self.email = settings["email"]
            self.password = settings["password"]
        except (AttributeError, KeyError, TypeError, ValueError):
            raise StorageError("Check the Supabase URL, publishable key and dedicated owner login.") from None
        self.client = client or httpx.Client(timeout=10, follow_redirects=False)
        self.token = None
        self.auth_lock = Lock()

    def request(self, method, path, **kwargs):
        try:
            response = self.client.request(method, self.url + path, **kwargs)
        except httpx.HTTPError:
            raise StorageError("The Supabase request did not complete.") from None
        return response

    def authenticate(self):
        response = self.request(
            "POST", "/auth/v1/token?grant_type=password", headers={"apikey": self.key},
            json={"email": self.email, "password": self.password},
        )
        if response.status_code != 200:
            raise StorageError("The dedicated Supabase owner login failed.")
        try:
            body = response.json()
            if body["user"]["id"] != self.owner or not body["access_token"]:
                raise ValueError
            self.token = body["access_token"]
        except (KeyError, TypeError, ValueError):
            raise StorageError("Supabase authenticated a different owner or returned no session.") from None

    def rest(self, method, params=None, **kwargs):
        with self.auth_lock:
            if self.token is None:
                self.authenticate()
            token = self.token
        headers = {
            "apikey": self.key, "Authorization": f"Bearer {token}",
            "Prefer": "return=representation",
        }
        query = None if method == "POST" else {"owner_id": f"eq.{self.owner}", **(params or {})}
        response = self.request(method, "/rest/v1/ramjobs_workspace", params=query, headers=headers, **kwargs)
        if response.status_code == 401:
            with self.auth_lock:
                if self.token == token:
                    self.token = None
            raise StorageError("The Supabase session expired. Reload and try again.")
        return response

    def read(self):
        response = self.rest("GET", {"select": "revision,payload"})
        if response.status_code != 200:
            raise StorageError("Could not read the Supabase workspace. Check the schema and owner policy.")
        rows = response.json()
        return (rows[0]["revision"], rows[0]["payload"]) if rows else (-1, empty_workspace())

    def compare_and_swap(self, revision, data):
        data = json.loads(encode(data))
        if revision == -1:
            response = self.rest("POST", json={"owner_id": self.owner, "revision": 0, "payload": data})
            if response.status_code == 409:
                return False
            if response.status_code != 201:
                raise StorageError("Could not create the Supabase workspace.")
            return True
        response = self.rest("PATCH", {"revision": f"eq.{revision}"},
                             json={"revision": revision + 1, "payload": data})
        if response.status_code != 200:
            raise StorageError("Could not update the Supabase workspace.")
        return bool(response.json())


def sqlite_snapshot(source=None):
    """Read a local workspace together with the Phase 1 tracker."""
    source = source or SQLiteWorkspace()
    _, local = source.read()
    legacy_jobs = {}
    with closing(source.connect()) as conn:
        legacy_table = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='jobs'").fetchone()
        if legacy_table:
            conn.row_factory = sqlite3.Row
            for row in conn.execute("SELECT * FROM jobs"):
                item = dict(row)
                try:
                    key = tracker.canonical_url(item["url"])
                except ValueError:
                    continue
                legacy_jobs.setdefault(key, item)

    local["jobs"].update(legacy_jobs)
    return local


def merge_backup(destination, incoming):
    """Merge backups with existing records taking precedence and queue drafts excluded."""
    def merge(state):
        for collection in ("jobs", "queue", "documents"):
            for key, item in incoming[collection].items():
                if collection == "queue" and item["status"] in {"approved", "draft"}:
                    continue
                state[collection].setdefault(key, item)
        for day, counters in incoming["usage"].items():
            usage = state["usage"].setdefault(day, {})
            for key, count in counters.items():
                usage[key] = max(count, usage.get(key, 0))
        return len(state["jobs"])
    return destination.mutate(merge)


def migrate_sqlite(destination, source=None):
    return merge_backup(destination, sqlite_snapshot(source))


def restore_backup(destination, contents):
    """Validate a versioned backup and merge into the current workspace."""
    try:
        if not 0 < len(contents) <= MAX_WORKSPACE_BYTES:
            raise ValueError
        backup = json.loads(contents)
        if backup["version"] != 1:
            raise ValueError
        data = backup["workspace"]
        for collection in ("jobs", "queue", "documents", "usage"):
            if not isinstance(data[collection], dict):
                raise ValueError
        for key, item in data["jobs"].items():
            if (tracker.canonical_url(item["url"]) != key or not all(
                    isinstance(item.get(field), str) for field in ("title", "location", "company", "description"))):
                raise ValueError
        for key, item in data["queue"].items():
            if tracker.canonical_url(item["job_url"]) != key or item["status"] not in {
                "approved", "draft", "sending", "accepted", "failed", "unconfirmed", "confirmed_manual",
            }:
                raise ValueError
            if item["status"] == "sending":
                item["status"] = "unconfirmed"
        for day, counters in data["usage"].items():
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) or not all(
                type(count) is int and count >= 0 for count in counters.values()
            ):
                raise ValueError
    except (AttributeError, KeyError, RecursionError, TypeError, ValueError):
        raise StorageError("This file is not a supported RamJobsUAE workspace backup.") from None
    count = merge_backup(destination, data)
    if isinstance(destination, SQLiteWorkspace) and destination.path == tracker.DB:
        tracker.restore_missing(data["jobs"].values())
    return count


class CloudTracker:
    """Keep the existing tracker behavior when cloud storage is enabled."""

    def __init__(self, workspace):
        self.workspace = workspace

    def jobs(self):
        _, state = self.workspace.read()
        return list(reversed(list(state["jobs"].values())))

    def save_many(self, records):
        def save_all(state):
            counts = {"added": 0, "existing": 0}
            for job in records:
                key = tracker.canonical_url(job["url"])
                old = state["jobs"].get(key)
                if old is None:
                    old = {"url": job["url"], "status": "New", "notes": "", "applied_at": None}
                    counts["added"] += 1
                else:
                    counts["existing"] += 1
                for field in ("title", "company", "location", "description", "source"):
                    old[field] = job.get(field) or (old.get(field, "") if field == "source" else "")
                state["jobs"][key] = old
            return counts

        return self.workspace.mutate(save_all)

    def save(self, job):
        return self.save_many([job])

    def update(self, url, status, notes):
        from datetime import datetime, timezone

        if status not in tracker.STATUSES:
            raise ValueError("Unknown application status.")

        def change(state):
            item = state["jobs"][tracker.canonical_url(url)]
            now = datetime.now(timezone.utc).isoformat(timespec="seconds")
            item.update(status=status, notes=notes, status_updated_at=now)
            if status == "Applied" and not item.get("applied_at"):
                item["applied_at"] = now

        self.workspace.mutate(change)
