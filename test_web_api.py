import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

try:
    from fastapi.testclient import TestClient
except ModuleNotFoundError as error:
    if error.name != "fastapi":
        raise
    raise unittest.SkipTest("Install requirements-web.txt to run companion API tests.") from None

from phase2_store import CloudTracker, SQLiteWorkspace
from web_api import COOKIE, Configuration, create_app

ORIGIN = "http://127.0.0.1:3000"
CV = "Synthetic Candidate\nBuilt SQL reports for internal analytics.\nAutomated Python audits."
JOB = {
    "url": "https://example.test/jobs/analyst", "company": "Example Employer", "title": "Data Analyst",
    "location": "Dubai, UAE", "description": "Use SQL and Python. Visa sponsorship is available.",
}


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
                               google_id="test-id",google_secret="test-secret",session_secret="x"*40)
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
        self.assertEqual(overview["sources"][0]["selected"],1)
        self.assertEqual(overview["days"][-1]["discovery"],1)
