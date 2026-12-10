"""Personal, mobile-friendly Streamlit dashboard."""

import csv
import hashlib
import io
import logging
import os

import streamlit as st

from auth_config import AuthConfigurationError, check_oauth_dependencies, validate_google_settings
from cv_parser import MAX_TEXT, parse_cv
from discovery import SOURCES, collect
from engine import PROVIDERS, explain_match, is_uae, listing_details, passes_filters
from tracker import STATUSES, canonical_url, jobs, save, save_many, update

EXPORT_FIELDS = (
    "title", "company", "location", "url", "source", "status", "notes", "applied_at",
    "status_updated_at", "description",
)
PAGE_SIZE = 15
LOGGER = logging.getLogger(__name__)


def authorize():
    if (os.getenv("RAMJOBS_LOCAL_ONLY") == "1"
            and st.get_option("server.address") in {"127.0.0.1", "::1"}):
        return
    try:
        owner, provider = validate_google_settings(st.secrets)
    except FileNotFoundError:
        st.error("Check that Streamlit Secrets contains valid [owner] and [auth] tables.")
        st.stop()
    except AuthConfigurationError as error:
        st.error(str(error))
        st.stop()

    if st.user.get("is_logged_in") is not True:
        try:
            check_oauth_dependencies()
        except Exception:
            LOGGER.error("Google OAuth dependency check failed. Check the installed requirements.")
            st.error("Google sign-in is unavailable. Ask the app owner to check the deployment dependencies.")
            st.stop()
        if st.button("Sign in with Google", type="primary"):
            try:
                st.login(provider)
            except Exception:
                LOGGER.error("Google sign-in could not start. Check the deployment's OAuth configuration.")
                st.error("Google sign-in could not start. Try again or ask the app owner to check the settings.")
        st.stop()
    email = str(st.user.get("email", "")).strip().casefold()
    if email != owner or st.user.get("email_verified") is not True:
        st.error("Sign in with the verified Google account configured for this dashboard.")
        if st.button("Sign out"):
            st.logout()
        st.stop()
    if st.button("Sign out"):
        for key in list(st.session_state):
            del st.session_state[key]
        st.logout()


def profile():
    with st.expander("CV and target role"):
        roles = st.text_input("Target role for matching", max_chars=200)
        uploaded = st.file_uploader("Upload CV", type=["pdf", "docx", "txt"])
        pasted = st.text_area("Or paste your CV text", max_chars=MAX_TEXT)
        st.caption("CV content stays in your session and is used only to calculate keyword matches.")
        if uploaded is None:
            st.session_state.pop("parsed_cv", None)
            return pasted, roles
        data = uploaded.getvalue()
        identity = (uploaded.name, hashlib.sha256(data).hexdigest())
        previous = st.session_state.get("parsed_cv")
        if previous is None or previous[0] != identity:
            try:
                st.session_state["parsed_cv"] = (identity, parse_cv(uploaded.name, data), "")
            except ValueError as error:
                st.session_state["parsed_cv"] = (identity, "", str(error))
            except Exception:
                st.session_state["parsed_cv"] = (identity, "", "Could not read this document. Try another file or paste your CV.")
        _, extracted, error = st.session_state["parsed_cv"]
        if error:
            st.warning(error)
        else:
            st.caption(f"Extracted {len(extracted):,} characters.")
        return pasted or extracted, roles


def import_sources(sources, uae_only=True):
    with st.spinner("Checking public employer feeds…"):
        records, reports = collect(sources, uae_only)
        if records:
            counts = save_many(records)
            st.success(f"{counts['added']} added · {counts['existing']} refreshed")
        elif all("error" not in report for report in reports):
            st.info("These feeds returned no matching listings.")
        for report in reports:
            label = f"{report['company']} · {report['provider']}"
            if "error" in report:
                st.warning(f"{label} could not be checked ({report['error']}).")
            else:
                st.caption(f"{label} · {report['selected']} matching of {report['fetched']} fetched")
                if report["invalid_urls"]:
                    st.caption(f"Skipped {report['invalid_urls']} listings with invalid URLs.")


def discover_tab():
    choices = st.multiselect("UAE employer feeds", list(SOURCES), default=list(SOURCES))
    if st.button("Find UAE jobs", type="primary", disabled=not choices):
        import_sources([SOURCES[name] for name in choices])
    with st.expander("Check another public employer board"):
        with st.form("custom_board"):
            provider = st.selectbox("Provider", PROVIDERS)
            board = st.text_input("Company board slug", max_chars=80)
            company = st.text_input("Employer name", max_chars=150)
            uae_only = st.checkbox("Import UAE listings only", True)
            if st.form_submit_button("Check board"):
                import_sources([(provider, board, company.strip() or board.strip())], uae_only)
    with st.expander("Add a vacancy manually"):
        with st.form("manual_job", clear_on_submit=True):
            url = st.text_input("Original vacancy URL", max_chars=2000)
            title = st.text_input("Job title", max_chars=250)
            company = st.text_input("Employer", max_chars=150)
            location = st.text_input("Location", max_chars=150)
            description = st.text_area("Job description", max_chars=MAX_TEXT)
            if st.form_submit_button("Save vacancy"):
                try:
                    canonical_url(url)
                    if not title.strip():
                        raise ValueError("Enter the job title.")
                    counts = save(dict(url=url.strip(), title=title.strip(), company=company.strip(),
                                       location=location.strip(), description=description, source="Manual"))
                except ValueError as error:
                    st.error(str(error))
                else:
                    st.success("Vacancy added." if counts["added"] else "Existing vacancy refreshed.")


def export_csv(records):
    def safe_cell(value):
        text = str(value or "")
        return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")) else text

    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=EXPORT_FIELDS)
    writer.writeheader()
    writer.writerows({key: safe_cell(row.get(key)) for key in EXPORT_FIELDS} for row in records)
    return output.getvalue()


def render_job(job, details, match):
    status = job["status"] or "New"
    headline = f"{job['title']} · {job['company'] or 'Employer unstated'} · {status}"
    if match is not None:
        headline += f" · {match['score']}% match"
    key = hashlib.sha256(job["url"].encode()).hexdigest()
    with st.expander(headline):
        st.text(f"{job['location'] or 'Location unstated'} · {job['source'] or 'Original tracker'}")
        st.text(f"Experience: {details['experience_evidence'] or 'Unstated'}")
        st.text(f"Salary: {details['salary_evidence'] or 'Unstated'}")
        if details["monthly_max"] is not None:
            st.caption(f"Advertised upper amount, approximately AED {details['monthly_max']:,}/month.")
        st.text(f"Overseas eligibility: {details['eligibility']}")
        if details["eligibility_evidence"]:
            st.text(details["eligibility_evidence"])
        if match is not None:
            st.caption(
                f"Title {match['title_points']}/55 · Job description {match['description_points']}/45. "
                "The score measures keyword overlap."
            )
            st.text("Title matches: " + (", ".join(match["title_matches"]) or "None"))
            st.text("CV matches: " + (", ".join(match["overlap"]) or "None"))
            st.text("Other listing terms: " + (", ".join(match["other_terms"]) or "None"))
        if job["description"]:
            st.text(job["description"])
        try:
            canonical_url(job["url"])
        except ValueError:
            st.caption("The saved listing URL is invalid.")
        else:
            st.link_button("Open employer listing", job["url"])
        if job["applied_at"]:
            st.caption(f"Application marked applied on {job['applied_at'][:10]} UTC.")
        with st.form(f"tracker-{key}"):
            next_status = st.selectbox("Application status", STATUSES,
                                       index=STATUSES.index(status) if status in STATUSES else 0)
            notes = st.text_area("Private notes", value=job["notes"] or "", max_chars=4000)
            if st.form_submit_button("Save tracking"):
                update(job["url"], next_status, notes)
                st.rerun()


def tracker_tab(cv, roles):
    records = jobs()
    if not records:
        st.info("Find UAE jobs or add a vacancy to start your tracker.")
        return
    with st.expander("Filter saved jobs"):
        uae_only = st.checkbox("UAE locations only", True)
        location = st.text_input("City or location")
        role = st.text_input("Role in the job title")
        use_years = st.checkbox("Filter by my years of experience")
        years = st.number_input("My experience (years)", 0, 60, disabled=not use_years)
        salary = st.number_input("Minimum advertised upper salary (AED/month)", 0, step=500)
        include_unknown = st.checkbox("Include unstated experience or salary", True)
        eligibility = st.selectbox("Overseas eligibility", ("Any", "Explicitly open", "Restricted", "Unstated"))
        status = st.selectbox("Application status", ("Any", *STATUSES))
    filtered = []
    for job in records:
        if uae_only and not is_uae(job["location"]):
            continue
        if status != "Any" and job["status"] != status:
            continue
        details = listing_details(job["description"] or "")
        if passes_filters(job, details, location=location.strip(), role=role, years=years if use_years else None,
                          minimum_salary=salary or None, eligibility=eligibility, include_unknown=include_unknown):
            filtered.append((job, details, explain_match(cv, roles, job) if cv or roles else None))

    filtered.sort(key=lambda result: result[2]["score"] if result[2] else 0, reverse=True)
    st.caption(f"{len(filtered)} shown · {len(records)} saved · Mark Applied after submitting on the employer site.")
    st.download_button("Export tracker CSV", export_csv(records), "applications.csv", "text/csv")
    if not filtered:
        st.info("No saved jobs match these filters.")
        return
    pages = (len(filtered) + PAGE_SIZE - 1) // PAGE_SIZE
    page = st.selectbox("Results page", range(1, pages + 1)) if pages > 1 else 1
    for job, details, result in filtered[(page - 1) * PAGE_SIZE:page * PAGE_SIZE]:
        render_job(job, details, result)


st.set_page_config(page_title="RamJobsUAE", page_icon="🇦🇪", layout="centered")
st.title("RamJobsUAE")
authorize()
cv_text, target_role = profile()
discover_tab_view, tracker_tab_view = st.tabs(["Discover jobs", "My tracker"])
with discover_tab_view:
    discover_tab()
with tracker_tab_view:
    tracker_tab(cv_text, target_role)
