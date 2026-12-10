"""Chromium integration test against a real local API and synthetic SQLite workspace."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
ORIGIN = "http://127.0.0.1:8539"
CV = "Synthetic Candidate\nBuilt SQL and Python reporting dashboards.\nImproved financial analytics and forecasting.\nManaged stakeholder communication and SQL data quality."
FIXTURE = """
from datetime import timedelta
from web_api import ui_state
from application_engine import enqueue, review, manual_confirmation, utcnow
from phase2_store import SQLiteWorkspace
import tracker

roles = (
    ('Data Analyst', 'Careem', 'Dubai', 'Greenhouse'),
    ('Senior Data Analyst', 'Apt Resources', 'Abu Dhabi', 'Workable'),
    ('Data Analyst, Reporting', 'Datadog', 'Dubai', 'Greenhouse'),
    ('Data Analyst – Finance', 'Tamara', 'Dubai', 'Greenhouse'),
    ('Operations Analyst', 'Deliveroo', 'Dubai', 'Greenhouse'),
    ('Business Intelligence Analyst', 'Brixio', 'Dubai', 'Workable'),
    ('Cloud Support Engineer', 'Accor', 'Dubai', 'SmartRecruiters'),
    ('Project Controls Analyst', 'Egis', 'Abu Dhabi', 'SmartRecruiters'),
    ('Financial Analyst', 'SGS', 'Dubai', 'SmartRecruiters'),
    ('Risk Analyst', 'OKX', 'Dubai', 'Greenhouse'),
    ('Supply Chain Analyst', 'Turner & Townsend', 'Dubai', 'SmartRecruiters'),
    ('Quality Assurance Analyst', 'Binance', 'Dubai', 'Lever'),
)
vacancies = []
for i,(role, employer, location, provider) in enumerate(roles):
    description = 'Use SQL and Python reporting, financial analytics and stakeholder communication.'
    if i % 3 == 0: description += ' Visa sponsorship is available. Salary: AED 14,000 per month.'
    if i % 4 == 0: description += ' 3 years of professional experience.'
    vacancies.append(dict(url=f'https://example.test/vacancies/{i}',title=role,company=employer,
                          location=location,source=provider,description=description))
tracker.save_many(vacancies)
store = SQLiteWorkspace()
for i in (4,5,6,7):
    key=enqueue(store,vacancies[i])
    review(store,key,'approve')
    manual_confirmation(store,key,f'Synthetic receipt S-{i:03d}')
    tracker.update(vacancies[i]['url'], 'Interview' if i==5 else 'Offer' if i==7 else 'Applied', '')
tracker.update(vacancies[8]['url'],'Shortlisted','Contact through employer portal.')
def populate(state):
    ui=ui_state(state)
    for source,provider in (('Careem','Greenhouse'),('Binance','Lever'),('Accor','SmartRecruiters'),('Brixio','Workable')):
        ui['sources'][source]=dict(company=source,provider=provider,selected=3,fetched=5,date=utcnow().isoformat())
    for i,count in enumerate([2,5,3,8,5,4,12]):
        when=utcnow()-timedelta(days=6-i)
        ui['activity'].append(dict(title='Vacancies refreshed', count=count,date=when.isoformat()))
        if i in (1,3,6):
            for j in range((i % 2)+1):
                state['documents'][f'synthetic-{i}-{j}']=dict(job_url=vacancies[9]['url'],format='pdf',created_at=when.isoformat())
store.mutate(populate)
"""


def run_browser(port, screenshots):
    with tempfile.TemporaryDirectory() as folder:
        env = dict(os.environ, RAMJOBS_WEB_LOCAL_ONLY="1", RAMJOBS_WEB_ORIGIN=port,
                   JOB_AGENT_DB=str(Path(folder) / "synthetic.db"))
        env.pop("RAMJOBS_WEB_SETTINGS_FILE", None)
        subprocess.run([sys.executable, "-c", FIXTURE], cwd=ROOT, env=env, check=True)
        with (Path(folder) / "server.log").open("w+") as log:
            process = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "web_api:app", "--host", "127.0.0.1", "--port",
                 port.rsplit(":",1)[-1], "--no-access-log"], cwd=ROOT, env=env, stdout=log, stderr=log,
            )
            try:
                for _ in range(60):
                    try:
                        with urlopen(port + "/healthz", timeout=1):
                            break
                    except OSError:
                        time.sleep(.25)
                else:
                    raise RuntimeError("The local browser-test API did not start.")
                with sync_playwright() as driver:
                    kwargs = {"headless": True}
                    executable = os.getenv("CHROMIUM_EXECUTABLE")
                    if executable:
                        kwargs["executable_path"] = executable
                    browser = driver.chromium.launch(**kwargs)
                    exercise(browser, port, screenshots)
                    browser.close()
            except Exception:
                log.seek(0)
                print(log.read())
                raise
            finally:
                process.terminate()
                process.wait(timeout=10)


def exercise(browser, server, screenshots):
    for width, height in ((360, 800), (390, 844), (768, 1024), (1440, 1000)):
        context = browser.new_context(viewport={"width": width, "height": height}, has_touch=width < 850,
                                      is_mobile=width < 850, accept_downloads=True, color_scheme="light")
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.set_default_timeout(12000)
        page.goto(server)
        page.wait_for_selector(".metric strong")
        expect(page.get_by_role("heading", name="Welcome back, Ram.")).to_be_visible()
        page.evaluate(
            """async ({cv, origin}) => {
            const response = await fetch(origin + '/api/profile', {
                method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({cv,roles:'Data Analyst'}),
            });
            if (!response.ok) throw new Error('Could not seed synthetic browser profile');
            }""", {"cv": CV, "origin": server},
        )
        page.reload()
        page.wait_for_selector(".recommend .job-row")
        page.wait_for_selector(".recharts-surface")
        check_width(page)
        if screenshots and width in (390, 1440):
            page.screenshot(path=str(screenshots / f"overview-{width}.png"), full_page=True)
        if width == 390:
            verify_all_feeds(page, server)
        page.get_by_role("button", name="Explore jobs").click()
        expect(page.get_by_role("heading", name="Discover jobs")).to_be_visible()
        page.get_by_label("Role keywords for job boards").fill("Senior DevOps Engineer")
        expect(page.get_by_role("link", name="Browse Naukrigulf UAE")).to_have_attribute(
            "href", "https://www.naukrigulf.com/senior-devops-engineer-jobs-in-uae",
        )
        expect(page.get_by_role("link", name="Browse LinkedIn UAE")).to_have_attribute(
            "href", "https://www.linkedin.com/jobs/search/?location=United+Arab+Emirates&keywords=Senior+DevOps+Engineer",
        )
        expect(page.get_by_role("link", name="Browse Indeed UAE")).to_have_attribute(
            "href", "https://ae.indeed.com/jobs?q=Senior+DevOps+Engineer&l=United+Arab+Emirates",
        )
        expect(page.get_by_role("link", name="Browse Bayt UAE")).to_be_visible()
        expect(page.get_by_role("link", name="Browse GulfTalent UAE")).to_be_visible()
        expect(page.get_by_role("link", name="Browse Jooble UAE")).to_be_visible()
        if width == 390:
            page.get_by_role("button", name="Refresh sources").click()
            page.get_by_text("Browse the employer registry", exact=True).click()
            page.get_by_label("Search employers or sectors").fill("Emirates")
            emirates = page.locator(".registry-list .source-row").filter(has=page.get_by_text("Emirates", exact=True))
            expect(emirates.get_by_role("link", name="Careers")).to_have_attribute("href", "https://www.emiratesgroupcareers.com/")
            page.get_by_role("button", name="Close dialog").click()
        page.wait_for_selector(".job-card")
        check_width(page)
        if screenshots and width == 1440:
            page.screenshot(path=str(screenshots / "jobs-1440.png"), full_page=True)
        page.get_by_label("Search jobs").fill("Careem")
        expect(page.get_by_role("heading", name="1 vacancy")).to_be_visible()
        expect(page.get_by_role("button", name="Data Analyst", exact=True)).to_be_visible()
        page.get_by_role("button", name="Tailor resume").first.click()
        expect(page.get_by_role("heading", name="AI Resume Studio")).to_be_visible()
        if width in (390, 1440):
            page.get_by_role("button", name="Tailor selected resumes").click()
            expect(page.get_by_role("heading", name="Tailored resume")).to_be_visible()
            check_width(page)
            if screenshots and width == 1440:
                page.screenshot(path=str(screenshots / "studio-1440.png"), full_page=True)
        if width == 390:
            with page.expect_download() as file:
                page.get_by_role("button", name="PDF", exact=True).click()
            assert Path(file.value.path()).read_bytes().startswith(b"%PDF-")
            page.get_by_role("button", name="Add to review queue").click()
            dialog=page.get_by_role("dialog")
            dialog.get_by_label("Recruitment email").fill("recruitment@example.test")
            dialog.get_by_label("Official source URL").fill("https://example.test/careers")
            dialog.get_by_label("I verified the address",exact=False).check()
            dialog.get_by_role("button", name="Queue for approval").click()
            expect(page.get_by_role("heading", name="Application tracker")).to_be_visible()
            page.get_by_role("button", name="Data Analyst", exact=False).last.click()
            page.get_by_role("button", name="Approve application").click()
            expect(page.get_by_role("dialog")).to_have_count(0)
            page.get_by_role("button", name="Data Analyst", exact=False).last.click()
            page.get_by_role("button", name="Run dry run").click()
            expect(page.get_by_text("Dry run passed. No email was sent.", exact=True)).to_be_visible()
            expect(page.get_by_role("button", name="Send one email")).to_have_count(0)
            page.get_by_role("button", name="Close dialog").click()
        if width < 801:
            page.get_by_role("navigation",name="Mobile navigation").get_by_role("button", name="Apply").click()
        else:
            page.get_by_role("navigation",name="Desktop navigation").get_by_role("button",name="Applications",exact=True).click()
        expect(page.get_by_role("heading",name="Application tracker")).to_be_visible()
        page.wait_for_selector(".kanban,.page>.job-list")
        check_width(page)
        if screenshots and width in (390,1440):
            page.screenshot(path=str(screenshots/f"tracker-{width}.png"),full_page=True)
        page.get_by_role("button", name="Use dark mode").click()
        assert page.locator("html").get_attribute("data-theme") == "dark"
        check_width(page)
        if screenshots and width == 390:
            page.screenshot(path=str(screenshots / "tracker-dark-390.png"),full_page=True)
        page.get_by_role("button",name="Notifications").click()
        expect(page.get_by_role("heading",name="Workspace notifications")).to_be_visible()
        page.keyboard.press("Escape")
        assert not errors, errors
        print(f"{width}px: overview, job filtering, Studio, tracker, layout and dark mode passed.")
        context.close()



def verify_all_feeds(page, server):
    registry = page.request.get(server + "/api/sources").json()["feeds"]
    batches = []

    def public_refresh(route):
        feeds = route.request.post_data_json["feeds"]
        batches.append(feeds)
        reports = []
        for feed in feeds:
            company, provider = feed.rsplit(" · ", 1)
            reports.append({"company": company, "provider": provider, "selected": 1})
        route.fulfill(json={"added":len(feeds),"existing":0,"reports":reports})

    page.route("**/api/discover", public_refresh)
    page.get_by_role("button", name=f"Show all {len(registry)} feeds").click()
    expect(page.locator(".source-panel .source-row")).to_have_count(len(registry))
    page.get_by_role("button", name="Manage sources").click()
    page.get_by_role("button", name=f"Refresh all verified feeds ({len(registry)})").click()
    expect(page.get_by_text(f"{len(registry)} added · 0 refreshed", exact=True)).to_be_visible()
    assert all(1 <= len(batch) <= 3 for batch in batches)
    assert [feed for batch in batches for feed in batch] == registry
    page.get_by_role("button", name="Close dialog").click()
    page.unroute("**/api/discover", public_refresh)

def check_width(page):
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Horizontal page overflow"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    run_browser(ORIGIN, args.screenshots)
