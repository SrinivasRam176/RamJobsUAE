"""Public job discovery, filtering, and explainable matching."""

import json
import re
from html import unescape
from urllib import parse, request

from tracker import jobs, save, update

SLUG = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}")
UAE = re.compile(
    r"\b(?:u\.?a\.?e\.?|united arab emirates|dubai|abu[ -]dhabi|sharjah|ajman|"
    r"fujairah|ras al[ -]khaimah|rak|umm al[ -]quwain|al ain|dibba)\b", re.I
)
PAGE_SIZE = 100
MAX_PAGES = 5
MAX_RESPONSE_BYTES = 16 * 1024 * 1024
PROVIDERS = ("Greenhouse", "Lever", "SmartRecruiters", "Ashby", "Workable")


def clean(value):
    return " ".join(unescape(re.sub(r"<[^>]*>", " ", unescape(value or ""))).split())


def fetch(url):
    headers = {"User-Agent": "RamJobsUAE/1.0", "Accept": "application/json"}
    with request.urlopen(request.Request(url, headers=headers), timeout=8) as response:
        body = response.read(MAX_RESPONSE_BYTES + 1)
    if len(body) > MAX_RESPONSE_BYTES:
        raise ValueError("Public board response exceeded the download limit.")
    return json.loads(body)


def public_record(url, title, company, location, description, provider):
    return dict(
        url=url, title=clean(title), company=clean(company), location=clean(location),
        description=clean(description), source=provider,
    )


def discover(provider, board, company):
    board = board.strip()
    if not SLUG.fullmatch(board):
        raise ValueError("Enter a company board slug using letters, numbers, hyphens or underscores.")
    if provider == "Greenhouse":
        payload = fetch(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true")
        return [
            public_record(row["absolute_url"], row["title"], company,
                          (row.get("location") or {}).get("name"), row.get("content"), provider)
            for row in payload["jobs"]
        ]
    if provider == "Lever":
        results = []
        for start in range(0, PAGE_SIZE * MAX_PAGES, PAGE_SIZE):
            rows = fetch(f"https://api.lever.co/v0/postings/{board}?mode=json&limit={PAGE_SIZE}&skip={start}")
            for row in rows:
                categories = row.get("categories") or {}
                locations = categories.get("allLocations") or [categories.get("location") or ""]
                description = " ".join(filter(None, [
                    row.get("descriptionPlain") or row.get("description"),
                    *(section.get("content") for section in row.get("lists", [])),
                    row.get("additionalPlain") or row.get("additional"),
                ]))
                results.append(public_record(row["hostedUrl"], row["text"], company,
                                             ", ".join(locations), description, provider))
            if len(rows) < PAGE_SIZE:
                break
        return results
    if provider == "SmartRecruiters":
        return company_postings(board, company)
    if provider == "Ashby":
        payload = fetch(f"https://api.ashbyhq.com/posting-api/job-board/{board}")
        results = []
        for row in payload["jobs"]:
            if row.get("isListed") is False:
                continue
            locations = [row.get("location") or ""]
            locations.extend(item.get("location") or "" for item in row.get("secondaryLocations") or [])
            results.append(public_record(row["jobUrl"], row["title"], company, ", ".join(filter(None, locations)),
                                         row.get("descriptionPlain") or row.get("descriptionHtml"), provider))
        return results
    if provider == "Workable":
        payload = fetch(f"https://www.workable.com/api/accounts/{board}?details=true")
        results = {}
        places = {}
        for row in payload["jobs"]:
            locations = [
                ", ".join(filter(None, (item.get("city"), item.get("region"), item.get("country"))))
                for item in row.get("locations") or [] if not item.get("hidden")
            ]
            if not locations and not row.get("locations"):
                locations = [", ".join(filter(None, (row.get("city"), row.get("country"))))]
            url = row["url"]
            places.setdefault(url, {}).update(dict.fromkeys(filter(None, locations)))
            if url not in results:
                results[url] = public_record(url, row["title"], company, "", row.get("description"), provider)
        for url, job in results.items():
            job["location"] = clean("; ".join(places[url]))
        return list(results.values())
    raise ValueError("Unsupported public job board provider.")


def company_postings(board, company):
    endpoint = f"https://api.smartrecruiters.com/v1/companies/{board}/postings"
    results = []
    # Limit detail calls on company feeds even if an employer has a large board.
    rows = fetch(f"{endpoint}?country=ae&limit=20")["content"][:20]
    for row in rows:
        location = row.get("location") or {}
        if (location.get("country") or "").casefold() != "ae":
            continue
        posting_id = row["id"]
        if not SLUG.fullmatch(posting_id):
            continue
        detail = fetch(f"{endpoint}/{parse.quote(posting_id, safe='')}")
        sections = (detail.get("jobAd") or {}).get("sections") or {}
        description = " ".join((section.get("text") or "") for section in sections.values() if section)
        place = ", ".join(filter(None, [location.get("city"), location.get("region"), "UAE"]))
        url = detail.get("postingUrl") or f"https://jobs.smartrecruiters.com/{board}/{posting_id}"
        results.append(public_record(url, row["name"], company, place, description, "SmartRecruiters"))
    return results


def is_uae(location):
    return bool(UAE.search(location or ""))


YEARS = re.compile(
    r"\b(\d{1,2})(?:\s*[-–—]\s*\d{1,2})?\s*\+?\s*(?:years?|yrs?)\s+"
    r"(?:(?:of|in|relevant|professional|work|industry|hands-on|minimum)\s+){0,4}experience\b", re.I
)
AED_AMOUNT = r"(?:\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?\s*[kK]\b|\d+)"
PAY = re.compile(
    rf"\b(?:AED|Dhs\.?)\s*({AED_AMOUNT})(?:\s*(?:to|[-–—])\s*(?:AED\s*)?({AED_AMOUNT}))?"
    rf"|\b({AED_AMOUNT})(?:\s*(?:to|[-–—])\s*({AED_AMOUNT}))?\s*(?:AED|Dhs\.?)\b", re.I
)
PAY_PERIOD = re.compile(
    r"(?:(?:per|/)\s*(month|year|hour|day|week)\b|\b(monthly|annually|yearly|annual|hourly|daily|weekly)\b)",
    re.I,
)
LOCAL_ONLY = re.compile(
    r"\b(?:no (?:visa )?sponsorship|(?:visa )?sponsorship (?:is )?not (?:available|provided|offered)|"
    r"must (?:already )?(?:be (?:currently )?(?:based|located|residing)|reside|live) in (?:the )?(?:UAE|Dubai|Abu Dhabi)|"
    r"(?:UAE|Emirati) nationals? only|(?:valid|own) UAE (?:residency|residence visa|work permit) required)\b", re.I
)
OVERSEAS = re.compile(
    r"\b(?:visa sponsorship (?:is )?(?:available|provided|offered)|we (?:offer|provide) visa sponsorship|"
    r"(?:international|overseas) (?:applicants|candidates) (?:are )?welcome)\b", re.I
)


def _amount(value):
    value = value.lower().replace(",", "").strip()
    return round(float(value[:-1]) * 1000) if value.endswith("k") else round(float(value))


def listing_details(description):
    years = YEARS.search(description)
    eligibility = LOCAL_ONLY.search(description) or OVERSEAS.search(description)
    pay_amount = pay_evidence = None
    for salary in PAY.finditer(description):
        before = description[max(0, salary.start() - 55):salary.start()]
        period = PAY_PERIOD.match(description[salary.end():].lstrip(" .,)("))
        if not period:
            period = re.search(r"\b(monthly|annual|yearly|hourly|daily|weekly)\s+(?:base\s+)?(?:salary|pay)\s*[:–-]?\s*$", before, re.I)
        pay_context = re.search(r"\b(?:salary|pay|compensation|remuneration)\s*[:–-]?\s*$", before, re.I)
        if not period and not pay_context:
            continue
        low, high, reverse_low, reverse_high = salary.groups()
        floor = _amount(low or reverse_low)
        ceiling = _amount(high or reverse_high) if high or reverse_high else floor
        unit = period.group(0).lower() if period else ""
        if "month" in unit:
            pay_amount = round(ceiling)
        elif "year" in unit or "annual" in unit:
            pay_amount = round(ceiling / 12)
        pay_evidence = salary.group(0)
        if period and period.start() == 0 and period.re is PAY_PERIOD:
            pay_evidence += f" {period.group(0)}"
        break
    return {
        "years": int(years.group(1)) if years else None,
        "experience_evidence": years.group(0) if years else None,
        "monthly_max": pay_amount,
        "salary_evidence": pay_evidence,
        "eligibility": ("Restricted" if LOCAL_ONLY.search(description) else "Explicitly open") if eligibility else "Unstated",
        "eligibility_evidence": eligibility.group(0) if eligibility else None,
    }


def passes_filters(job, details, *, location="", role="", years=None, minimum_salary=None,
                   eligibility="Any", include_unknown=True):
    if location and location.casefold() not in job["location"].casefold():
        return False
    if role and not all(term in job["title"].casefold() for term in role.casefold().split()):
        return False
    for available, expected, higher in (
        (details["years"], years, False), (details["monthly_max"], minimum_salary, True),
    ):
        if expected is None:
            continue
        if available is None:
            if not include_unknown:
                return False
        elif (higher and available < expected) or (not higher and available > expected):
            return False
    return eligibility == "Any" or details["eligibility"] == eligibility


STOP = set(
    "the and with for you your our are will have from that this job work role years experience "
    "skills about into who what all can must their team using ability knowledge strong preferred "
    "required responsibilities candidate company including more such".split()
)


def tokens(text):
    return {token.strip(".-") for token in re.findall(r"[a-z][a-z0-9+#.-]*", text.lower())
            if len(token.strip(".-")) >= 2 or token == "r"} - STOP


def explain_match(cv, roles, job):
    resume = tokens(cv)
    target = tokens(roles)
    title = tokens(job["title"])
    description = tokens(job["description"])
    title_reference = target or title
    title_matches = (target & title) if target else (resume & title)
    common = resume & description
    title_points = 55 * len(title_matches) / max(1, len(title_reference))
    description_points = 45 * len(common) / max(1, len(description))
    return {
        "score": round(title_points + description_points),
        "title_points": round(title_points, 1),
        "description_points": round(description_points, 1),
        "title_matches": sorted(title_matches),
        "title_total": len(title_reference),
        "description_total": len(description),
        "overlap": sorted(common),
        "other_terms": sorted(description - resume)[:20],
    }


def match(cv, roles, job):
    result = explain_match(cv, roles, job)
    return result["score"], result["overlap"], result["other_terms"]
