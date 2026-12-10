"""Opt-in keyword search through Jooble's official, key-authenticated REST API."""

import json
from urllib import error, parse, request

from engine import is_uae, public_record
from tracker import canonical_url

JOOBLE_SOURCE = "Jooble"
MAX_RESPONSE_BYTES = 1024 * 1024
MAX_RESULTS = 30


class JobSearchError(ValueError):
    """A search failure that can be shown without exposing credentials."""


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def jooble_search(api_key, keywords, location):
    """Return unique UAE results from a single request, preserving the original job URLs."""
    url = f"https://jooble.org/api/{parse.quote(api_key, safe='')}"
    payload = json.dumps({"keywords": keywords, "location": location}).encode()
    query = request.Request(url, data=payload, method="POST",
                            headers={"Content-Type": "application/json", "Accept": "application/json"})
    try:
        with request.build_opener(NoRedirect).open(query, timeout=10) as response:
            body = response.read(MAX_RESPONSE_BYTES + 1)
        if len(body) > MAX_RESPONSE_BYTES:
            raise JobSearchError("Jooble returned a response beyond the search limit.")
        results = json.loads(body)
    except error.HTTPError as exc:
        if exc.code == 429:
            raise JobSearchError("Jooble’s search limit was reached. Try again later.") from None
        if exc.code in (401, 403):
            raise JobSearchError("Jooble did not accept this service’s API credentials.") from None
        raise JobSearchError(f"Jooble search returned HTTP {exc.code}.") from None
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise JobSearchError("Jooble search could not be completed. Try again later.") from None

    rows = results.get("jobs") if isinstance(results, dict) else None
    if not isinstance(rows, list):
        raise JobSearchError("Jooble returned an unexpected search response.")

    def text(row, key):
        value = row.get(key)
        return value if isinstance(value, str) else ""

    jobs = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        place = text(row, "location")
        if place.strip().casefold() == "ae":
            place = "United Arab Emirates"
        if not is_uae(place):
            continue
        link = text(row, "link").strip()
        if not link.startswith("https://"):
            continue
        try:
            key = canonical_url(link)
        except ValueError:
            continue
        job = public_record(link, text(row, "title"), text(row, "company"), place,
                            text(row, "snippet")[:6000], JOOBLE_SOURCE)
        if job["title"]:
            jobs.setdefault(key, job)
        if len(jobs) >= MAX_RESULTS:
            break
    return list(jobs.values())
