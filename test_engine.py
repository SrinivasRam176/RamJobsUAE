import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import patch

from docx import Document
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from streamlit.testing.v1 import AppTest

import engine
from cv_parser import parse_cv
from discovery import collect
from tracker import canonical_url


class TrackerTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.db = Path(folder) / "test.db"
        self.enterContext(patch("tracker.DB", self.db))
        self.job = dict(url="https://boards.greenhouse.io/example/jobs/123?gh_src=referral",
                        title="Data Analyst", company="Example", location="Dubai",
                        description="SQL and Python reporting", source="Greenhouse")

    def test_refresh_deduplicates_and_preserves_application(self):
        self.assertEqual(engine.save(self.job), {"added": 1, "existing": 0})
        engine.update(self.job["url"], "Applied", "Confirmed on employer site")
        applied_at = engine.jobs()[0]["applied_at"]
        alternate = "https://job-boards.greenhouse.io/example/jobs/123/?utm_campaign=x#details"
        self.assertEqual(engine.save({**self.job, "url": alternate}), {"added": 0, "existing": 1})
        engine.update(self.job["url"], "Interview", "Scheduled")
        self.assertEqual(len(engine.jobs()), 1)
        self.assertEqual(engine.jobs()[0]["status"], "Interview")
        self.assertEqual(engine.jobs()[0]["applied_at"], applied_at)

    def test_legacy_database_is_upgraded(self):
        with sqlite3.connect(self.db) as conn:
            conn.execute("CREATE TABLE jobs (url TEXT PRIMARY KEY, title TEXT, company TEXT, location TEXT, description TEXT, status TEXT, notes TEXT)")
            conn.execute("INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (self.job["url"], "Analyst", "Example", "Dubai", "SQL", "Applied", "Existing note"))
        engine.save({**self.job, "url": "https://job-boards.greenhouse.io/example/jobs/123"})
        self.assertEqual(len(engine.jobs()), 1)
        self.assertEqual(engine.jobs()[0]["notes"], "Existing note")
        self.assertEqual(engine.jobs()[0]["status"], "Applied")
        self.assertIsNone(engine.jobs()[0]["applied_at"])

    def test_canonical_preserves_job_identifier_and_rejects_credentials(self):
        self.assertNotEqual(canonical_url("https://example.com/job?id=1&source=abc"),
                            canonical_url("https://example.com/job?id=2&source=abc"))
        self.assertEqual(canonical_url("https://jobs.lever.co/company/job/apply"),
                         "https://jobs.lever.co/company/job")
        with self.assertRaises(ValueError):
            canonical_url("https://user:password@example.com/job")

    def test_dashboard_import_filter_track_and_export(self):
        with patch.dict("os.environ", {"RAMJOBS_LOCAL_ONLY": "1"}), \
                patch("streamlit.get_option", side_effect=self._streamlit_option()), \
                patch("discovery.discover", return_value=[self.job]):
            app = AppTest.from_file("app.py").run()
            self.assertEqual(len(app.exception), 0)
            next(button for button in app.button if button.label == "Find UAE jobs").click().run()
            self.assertEqual(len(app.exception), 0)
            self.assertEqual(len(engine.jobs()), 1)
            next(widget for widget in app.selectbox if widget.label == "Application status"
                 and "Applied" in widget.options and "Any" not in widget.options).set_value("Applied")
            next(area for area in app.text_area if area.label == "Private notes").set_value("Confirmed")
            next(button for button in app.button if button.label == "Save tracking").click().run()
            self.assertEqual(len(app.exception), 0)
            self.assertEqual(engine.jobs()[0]["status"], "Applied")
            self.assertEqual(engine.jobs()[0]["notes"], "Confirmed")
            self.assertEqual(len(app.get("download_button")), 1)

    @staticmethod
    def _streamlit_option():
        import streamlit
        get_option = streamlit.get_option
        return lambda key: "127.0.0.1" if key == "server.address" else get_option(key)

    def test_dashboard_blocks_public_access_without_secrets(self):
        with patch.dict("os.environ", {"RAMJOBS_LOCAL_ONLY": "1"}), \
                patch("streamlit.secrets", {}):
            app = AppTest.from_file("app.py").run()
        self.assertEqual(len(app.exception), 0)
        self.assertIn("owner email", app.error[0].value)
        self.assertEqual(len(app.get("file_uploader")), 0)


    def test_dashboard_rejects_a_different_signed_in_user(self):
        class OtherUser(dict):
            is_logged_in = True

        with patch("streamlit.secrets", {"owner": {"email": "owner@example.com"}}), \
                patch("streamlit.user", OtherUser(email="other@example.com", email_verified=True)):
            app = AppTest.from_file("app.py").run()
        self.assertEqual(len(app.exception), 0)
        self.assertIn("verified Google account", app.error[0].value)
        self.assertEqual(len(app.get("file_uploader")), 0)


class DiscoveryTests(unittest.TestCase):
    def test_greenhouse_normalizes_description(self):
        rows = {"jobs": [
            {"absolute_url": "https://example.com/a", "title": "Analyst",
             "location": {"name": "Dubai"}, "content": "&lt;p&gt;SQL&lt;/p&gt;"},
        ]}
        with patch.object(engine, "fetch", return_value=rows) as mock:
            result = engine.discover("Greenhouse", "example", "Example")
        self.assertEqual(result[0]["description"], "SQL")
        self.assertIn("content=true", mock.call_args.args[0])

    def test_lever_uses_all_locations_and_requirements(self):
        rows = [{"hostedUrl": "https://example.com/b", "text": "Analyst",
                 "categories": {"location": "London", "allLocations": ["London", "Dubai"]},
                 "descriptionPlain": "Python", "lists": [{"content": "<li>SQL</li>"}]}]
        with patch.object(engine, "fetch", side_effect=[rows, []]) as mock, patch.object(engine, "PAGE_SIZE", 1):
            result = engine.discover("Lever", "example", "Example")
        self.assertTrue(engine.is_uae(result[0]["location"]))
        self.assertEqual(result[0]["description"], "Python SQL")
        self.assertIn("skip=1", mock.call_args.args[0])

    def test_smartrecruiters_country_and_details(self):
        summary = {"content": [{"id": "abc", "name": "Analyst", "location": {"city": "Dubai", "country": "ae"}},
                               {"id": "def", "name": "Analyst", "location": {"country": "fr"}}]}
        detail = {"jobAd": {"sections": {"qualifications": {"text": "<p>3 years of experience</p>"}}}}
        with patch.object(engine, "fetch", side_effect=[summary, detail]) as mock:
            result = engine.discover("SmartRecruiters", "sample", "Sample")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["description"], "3 years of experience")
        self.assertEqual(result[0]["url"], "https://jobs.smartrecruiters.com/sample/abc")
        self.assertEqual(mock.call_count, 2)

    def test_source_failure_does_not_erase_other_listings(self):
        failure = HTTPError("https://example.com", 429, "Rate limited", {}, None)
        with patch("discovery.discover", side_effect=[failure, [
            {"url": "https://example.com/job", "location": "Dubai"},
            {"url": "https://example.com/no", "location": "London"},
        ]]):
            listings, reports = collect([("Greenhouse", "one", "One"), ("Lever", "two", "Two")])
        self.assertEqual(len(listings), 1)
        self.assertEqual(reports[0]["error"], "HTTP 429")
        self.assertEqual(reports[1]["selected"], 1)

    def test_rejects_arbitrary_endpoints(self):
        with patch.object(engine, "fetch") as mock, self.assertRaises(ValueError):
            engine.discover("Greenhouse", "https://example.com", "Example")
        mock.assert_not_called()


class FilterMatchTests(unittest.TestCase):
    def test_filters_and_evidence(self):
        job = dict(title="Data Analyst", location="Dubai, UAE", description=(
            "3–5 years of professional experience. Salary: AED 96,000 to 120,000 per year. "
            "Visa sponsorship is available. Python and SQL."
        ))
        details = engine.listing_details(job["description"])
        self.assertEqual(details["years"], 3)
        self.assertEqual(details["monthly_max"], 10_000)
        self.assertEqual(details["eligibility"], "Explicitly open")
        self.assertTrue(engine.passes_filters(job, details, location="Dubai", role="analyst",
                                              years=3, minimum_salary=10_000, eligibility="Explicitly open"))
        self.assertFalse(engine.passes_filters(job, details, minimum_salary=10_001))
        self.assertFalse(engine.passes_filters(job, details, years=2))
        result = engine.explain_match("SQL Python", "Data Analyst", job)
        self.assertEqual(result["title_points"], 55)
        self.assertEqual(result["overlap"], ["python", "sql"])

    def test_unknowns_and_restriction_precedence(self):
        job = dict(title="Analyst", location="London", description="Manage an AED 10,000 budget.")
        details = engine.listing_details(job["description"])
        self.assertFalse(engine.is_uae(job["location"]))
        self.assertIsNone(details["monthly_max"])
        self.assertTrue(engine.passes_filters(job, details, minimum_salary=5000))
        self.assertFalse(engine.passes_filters(job, details, minimum_salary=5000, include_unknown=False))
        restricted = engine.listing_details("International applicants welcome. No visa sponsorship.")
        self.assertEqual(restricted["eligibility"], "Restricted")
        self.assertEqual(engine.listing_details("Monthly salary: AED 12k")["monthly_max"], 12000)
        self.assertEqual(engine.tokens("C++ C# SQL."), {"c++", "c#", "sql"})


class CVTests(unittest.TestCase):
    def test_pdf_text_and_scan(self):
        writer = PdfWriter()
        page = writer.add_blank_page(width=200, height=200)
        font = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
        })
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 12 Tf 10 150 Td (Python SQL) Tj ET")
        page[NameObject("/Contents")] = stream
        output = io.BytesIO()
        writer.write(output)
        self.assertEqual(parse_cv("sample.pdf", output.getvalue()), "Python SQL")

        blank = PdfWriter()
        blank.add_blank_page(width=200, height=200)
        output = io.BytesIO()
        blank.write(output)
        with self.assertRaisesRegex(ValueError, "No text found"):
            parse_cv("scan.pdf", output.getvalue())

    def test_docx_paragraphs_and_tables(self):
        document = Document()
        document.add_paragraph("Data analyst")
        table = document.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "SQL"
        table.cell(0, 1).text = "Python"
        output = io.BytesIO()
        document.save(output)
        self.assertEqual(parse_cv("sample.docx", output.getvalue()), "Data analyst\nSQL | Python")

    def test_upload_limit(self):
        with self.assertRaisesRegex(ValueError, "5 MB"):
            parse_cv("sample.pdf", b"x" * (5 * 1024 * 1024 + 1))
