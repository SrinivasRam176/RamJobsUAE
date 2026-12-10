import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

try:
    from fastapi.responses import RedirectResponse
    from fastapi.testclient import TestClient
except ModuleNotFoundError as error:
    if error.name != "fastapi":
        raise
    raise unittest.SkipTest("Install requirements-web.txt to run companion API tests.") from None

from phase2_store import CloudTracker, SQLiteWorkspace
from web_api import CONFIG_LOGGER, COOKIE, Configuration, create_app

ORIGIN = "http://127.0.0.1:3000"
CV = "Synthetic Candidate\nBuilt SQL reports for internal analytics.\nAutomated Python audits."
JOB = {
    "url": "https://example.test/jobs/analyst", "company": "Example Employer", "title": "Data Analyst",
    "location": "Dubai, UAE", "description": "Use SQL and Python. Visa sponsorship is available.",
}


SETTINGS = """
[web]
origin = "https://synthetic.onrender.com/"
owner_email = "Owner@example.test"
session_secret = "synthetic-session-value-do-not-log-123456"
[google]
client_id = "123-synthetic.apps.googleusercontent.com"
client_secret = "synthetic-oauth-value-do-not-log"
[supabase]
url = "https://synthetic.supabase.co"
publishable_key = "sb_publishable_synthetic"
owner_id = "00000000-0000-0000-0000-000000000001"
email = "storage@example.test"
password = "synthetic-storage-value-do-not-log"
"""


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.default = self.folder / "ramjobs-web.toml"
        self.enterContext(patch("web_api.RENDER_SETTINGS_FILE", self.default))
        self.enterContext(patch.dict(os.environ, {}, clear=True))

    def load(self):
        with self.assertLogs(CONFIG_LOGGER, level="INFO") as logs:
            config = Configuration.environment()
        return config, "\n".join(logs.output)

    def test_default_secret_file_loads_without_environment_variables(self):
        self.default.write_text(SETTINGS)
        config, log = self.load()
        self.assertTrue(config.configured)
        self.assertEqual(config.origin, "https://synthetic.onrender.com")
        self.assertEqual(config.owner_email, "owner@example.test")
        self.assertEqual(config.supabase["owner_id"], "00000000-0000-0000-0000-000000000001")
        self.assertIn("exists=yes readable=yes parsed=yes", log)
        self.assertIn("validation passed", log)
        for value in (config.google_id, config.google_secret, config.session_secret,
                      config.owner_email, config.supabase["password"], config.origin):
            self.assertNotIn(value, log)

    def test_missing_default_file_reports_names_and_blocks_authentication(self):
        config, log = self.load()
        self.assertFalse(config.configured)
        self.assertIn("exists=no readable=no parsed=no", log)
        for field in ("web.origin", "web.owner_email", "web.session_secret", "google.client_id", "google.client_secret"):
            self.assertIn(field, log)
        with TestClient(create_app(config)) as client:
            self.assertEqual(client.get("/auth/google", follow_redirects=False).headers["location"], "/?auth=setup")
            self.assertEqual(client.get("/api/session").status_code, 401)

    def test_explicit_missing_path_does_not_load_a_different_file(self):
        self.default.write_text(SETTINGS)
        os.environ["RAMJOBS_WEB_SETTINGS_FILE"] = str(self.folder / "wrong-path")
        config, log = self.load()
        self.assertFalse(config.configured)
        self.assertIn("RAMJOBS_WEB_SETTINGS_FILE", log)
        self.assertNotIn("wrong-path", log)

    def test_explicit_path_and_origin_override_take_precedence(self):
        explicit = self.folder / "override.toml"
        explicit.write_text(SETTINGS)
        self.default.write_text("[invalid")
        os.environ.update(RAMJOBS_WEB_SETTINGS_FILE=str(explicit), RAMJOBS_WEB_ORIGIN="https://override.example.test")
        config, log = self.load()
        self.assertTrue(config.configured)
        self.assertEqual(config.origin, "https://override.example.test")
        self.assertIn("exists=yes readable=yes parsed=yes", log)

    def test_render_settings_start_google_redirect_with_configured_callback(self):
        self.default.write_text(SETTINGS)
        config, _ = self.load()
        with TestClient(create_app(config)) as client, patch(
            "authlib.integrations.starlette_client.StarletteOAuth2App.authorize_redirect",
            new_callable=AsyncMock,
            return_value=RedirectResponse("https://accounts.google.com/"),
        ) as redirect:
            response = client.get("/auth/google", follow_redirects=False)
        self.assertEqual(response.headers["location"], "https://accounts.google.com/")
        self.assertEqual(redirect.await_args.args[1], "https://synthetic.onrender.com/auth/google/callback")

    def test_blank_file_override_uses_the_default(self):
        self.default.write_text(SETTINGS)
        os.environ["RAMJOBS_WEB_SETTINGS_FILE"] = " "
        self.assertTrue(self.load()[0].configured)

    def test_unreadable_file_logs_only_access_state(self):
        self.default.write_text(SETTINGS)
        with patch.object(Path, "read_bytes", side_effect=PermissionError("synthetic permission details")):
            config, log = self.load()
        self.assertFalse(config.configured)
        self.assertIn("exists=yes readable=no parsed=no", log)
        self.assertNotIn("synthetic permission details", log)

    def test_malformed_toml_and_invalid_encoding_never_log_source(self):
        for contents in (b'[google]\nclient_secret = ["synthetic-content"\n', b"\xffsynthetic-content"):
            with self.subTest(contents=contents):
                self.default.write_bytes(contents)
                config, log = self.load()
                self.assertFalse(config.configured)
                self.assertIn("exists=yes readable=yes parsed=no", log)
                self.assertNotIn("synthetic-content", log)

    def test_malformed_google_settings_name_fields_without_values(self):
        data = SETTINGS.replace("https://synthetic.onrender.com/", "https://[broken")
        data = data.replace("Owner@example.test", "invalid-owner")
        data = data.replace("123-synthetic.apps.googleusercontent.com", "invalid-client")
        data = data.replace("synthetic-oauth-value-do-not-log", "YOUR_GOOGLE_CLIENT_SECRET")
        data = data.replace("synthetic-session-value-do-not-log-123456", "short-cookie")
        self.default.write_text(data)
        config, log = self.load()
        self.assertFalse(config.configured)
        for field in ("web.origin", "web.owner_email", "web.session_secret", "google.client_id", "google.client_secret"):
            self.assertIn(field, log)
        for value in ("[broken", "invalid-owner", "invalid-client", "short-cookie", "YOUR_GOOGLE_CLIENT_SECRET"):
            self.assertNotIn(value, log)

    def test_render_disables_local_test_flag(self):
        os.environ.update(RENDER="true", RAMJOBS_WEB_LOCAL_ONLY="1")
        config, _ = self.load()
        self.assertFalse(config.local_only)
        self.assertFalse(config.configured)


class ApiTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = SQLiteWorkspace(folder / "test.db")
        self.client = self.enterContext(TestClient(
            create_app(Configuration(local_only=True), self.store, CloudTracker(self.store)),
            base_url=ORIGIN, client=("127.0.0.1", 51000), headers={"Origin": ORIGIN},
        ))

    def seed(self):
        self.assertEqual(self.client.post("/api/job/manual", json=JOB).status_code, 201)

    def test_empty_stats_then_only_database_counts_and_filters(self):
        response = self.client.get("/api/dashboard")
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(set(response.json()["stats"].values()), {0})
        self.seed()
        self.client.put("/api/profile", json={"cv": CV}).raise_for_status()
        self.assertEqual(self.client.get("/api/jobs", params={"industry":"Consulting"}).json()["total"], 0)
        result = self.client.get("/api/jobs", params={"q":"Analyst","location":"Dubai","eligibility":"Explicitly open"}).json()
        self.assertEqual(result["total"], 1)
        self.assertGreater(result["items"][0]["match"]["score"], 0)
        self.assertEqual(self.client.get("/api/dashboard").json()["stats"]["eligible"], 1)

    def test_jooble_import_is_opt_in_and_persists_matching_jobs(self):
        body = {"keywords": "Senior DevOps Engineer", "location": "Dubai"}
        self.assertEqual(self.client.post("/api/discover/jooble", json=body).status_code, 400)
        key = "synthetic-jooble-key"
        config = Configuration(local_only=True, jooble_key=key)
        with TestClient(create_app(config, self.store, CloudTracker(self.store)),
                        base_url=ORIGIN, client=("127.0.0.1", 51000), headers={"Origin": ORIGIN}) as enabled:
            self.assertTrue(enabled.get("/api/session").json()["jooble"])
            self.assertNotIn(key, enabled.get("/api/session").text)
            with patch("web_api.jooble_search", return_value=[{**JOB, "source": "Jooble"}]) as search:
                response = enabled.post("/api/discover/jooble", json=body)
                self.assertEqual(response.json(), {"results": 1, "source": "Jooble", "added": 1, "existing": 0})
                search.assert_called_once_with(key, "Senior DevOps Engineer", "Dubai")
                self.assertEqual(enabled.get("/api/jobs", params={"source": "Jooble"}).json()["total"], 1)

    def test_manual_portal_jobs_are_labeled_and_filterable_without_external_fetch(self):
        urls = {
            "LinkedIn": "https://www.linkedin.com/jobs/view/123/",
            "Naukrigulf": "https://www.naukrigulf.com/example-job-jid-123",
            "Bayt": "https://www.bayt.com/en/uae/jobs/example-123/",
            "Indeed": "https://ae.indeed.com/viewjob?jk=123",
            "GulfTalent": "https://www.gulftalent.com/uae/jobs/example-123",
        }
        with patch("web_api.collect") as collect:
            for label, url in urls.items():
                self.client.post("/api/job/manual", json={**JOB, "url": url}).raise_for_status()
                item = self.client.get("/api/jobs", params={"source": label}).json()["items"][0]
                self.assertEqual(item["url"], url)
                self.assertEqual(item["source"], label)
            collect.assert_not_called()
        self.client.post("/api/job/manual", json={**JOB, "url": "https://linkedin.com.example.test/jobs/123"}).raise_for_status()
        self.assertEqual(self.client.get("/api/jobs", params={"source": "LinkedIn"}).json()["total"], 1)
        self.assertEqual(self.client.get("/api/jobs", params={"source": "Manual"}).json()["total"], 1)

    def test_owner_cookie_cannot_forge_local_access(self):
        other = TestClient(create_app(Configuration(), self.store), base_url=ORIGIN, client=("127.0.0.1", 51000))
        for cookie in ("local-test", "made-up-session"):
            self.assertEqual(other.get("/api/dashboard", cookies={COOKIE:cookie}).status_code, 401)
        self.assertEqual(self.client.get("/api/dashboard", headers={"host":"wrong.example"}).status_code, 401)

    def test_unsafe_cross_origin_write_rejected(self):
        response = self.client.post("/api/job/manual", json=JOB, headers={"Origin":"https://attacker.example"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get("/api/jobs").json()["total"], 0)

    def test_verified_google_owner_creates_opaque_secure_session(self):
        config = Configuration(origin="https://web.example.test",owner_email="owner@example.test",
                               google_id="123-synthetic.apps.googleusercontent.com",google_secret="test-secret",session_secret="x"*40)
        with TestClient(create_app(config,self.store),base_url=config.origin) as signed:
            with patch("authlib.integrations.starlette_client.StarletteOAuth2App.authorize_access_token",new_callable=AsyncMock) as mock:
                mock.return_value = {"access_token":"private-token","userinfo":{
                    "email":"stranger@example.test","email_verified":True,"given_name":"Stranger",
                }}
                response=signed.get("/auth/google/callback",follow_redirects=False)
                self.assertEqual(response.headers["location"], "/?auth=owner")
                self.assertEqual(signed.get("/api/session").status_code,401)
                mock.return_value["userinfo"].update(email="owner@example.test",given_name="Ram")
                response=signed.get("/auth/google/callback",follow_redirects=False)
                self.assertIn("HttpOnly",response.headers["set-cookie"])
                self.assertIn("Secure",response.headers["set-cookie"])
                self.assertNotIn("private-token",response.headers["set-cookie"])
                self.assertEqual(signed.get("/api/session").json()["name"],"Ram")

    def test_resume_queue_dry_run_then_no_unconfigured_real_delivery(self):
        self.seed()
        self.client.put("/api/profile",json={"cv":CV}).raise_for_status()
        draft=self.client.post("/api/tailor",json={"urls":[JOB["url"]]}).json()["drafts"][0]
        self.assertEqual(draft["result"]["method"],"Local evidence selection")
        response=self.client.post("/api/document",json={"url":JOB["url"],"format":"pdf"})
        self.assertTrue(response.content.startswith(b"%PDF-"))
        queue=self.client.post("/api/queue",json={
            "url":JOB["url"],"format":"pdf","recipient":"recruitment@example.test",
            "evidence_url":"https://example.test/careers","verified":True,
            "subject":draft["subject"],"body":draft["email"],
        })
        key=queue.json()["key"]
        self.assertEqual(self.client.post("/api/queue",json={"url":JOB["url"]}).status_code,400)
        def action(name):
            return self.client.post("/api/queue/action",params={"key":key},json={"action":name,"confirm":True})
        self.assertEqual(action("dry-run").status_code,400)
        self.assertEqual(action("approve").status_code,200)
        self.assertEqual(action("dry-run").json()["status"],"dry_run")
        self.assertEqual(action("send").status_code,400)
        self.assertEqual(self.client.get("/api/queue").json()["items"][0]["status"],"approved")
        self.assertNotIn(CV,self.client.get("/api/backup").text)

    def test_manual_evidence_advances_existing_tracker(self):
        self.seed()
        key=self.client.post("/api/queue",json={"url":JOB["url"]}).json()["key"]
        for action,evidence in (("approve",""),("receipt","Reference SYNTH-123")):
            self.client.post("/api/queue/action",params={"key":key},json={"action":action,"evidence":evidence}).raise_for_status()
        job=self.client.get("/api/job",params={"url":JOB["url"]}).json()
        self.assertEqual(job["stage"],"Applied")
        self.assertEqual(job["delivery"],"confirmed_manual")
        self.assertEqual(self.client.get("/api/dashboard").json()["stats"]["applications"],1)

    def test_source_health_records_actual_result(self):
        reports=[{"company":"Careem","provider":"Greenhouse","fetched":1,"selected":1}]
        with patch("web_api.collect",return_value=([JOB],reports)):
            self.client.post("/api/discover",json={"feeds":["Careem · Greenhouse"]}).raise_for_status()
        overview=self.client.get("/api/dashboard").json()
        sources = {f"{source['company']} · {source['provider']}": source for source in overview["sources"]}
        registry = self.client.get("/api/sources").json()["feeds"]
        self.assertEqual(set(sources), set(registry))
        self.assertEqual(sources["Careem · Greenhouse"]["selected"], 1)
        self.assertNotIn("date", sources["Binance · Lever"])
        self.assertEqual(overview["days"][-1]["discovery"],1)
