import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from job_search import JobSearchError, jooble_search


class JoobleTests(unittest.TestCase):
    def test_post_uses_only_role_and_location_and_keeps_unique_uae_jobs(self):
        vacancy = {"title": "Senior DevOps Engineer", "location": "Dubai, UAE",
                   "link": "https://example.test/vacancies/12", "company": "Example",
                   "snippet": "<p>Kubernetes and Terraform</p>"}
        rows = [
            vacancy,
            {**vacancy, "link": vacancy["link"] + "?utm_medium=example"},
            {**vacancy, "location": "Bengaluru, India"},
            {**vacancy, "link": "javascript:alert(1)"},
            {**vacancy, "link": "https://example.test/vacancies/13", "location": "AE"},
            {"title": "Unlocated vacancy"},
        ]
        with patch("job_search.request.build_opener") as opener:
            opener.return_value.open.return_value = io.BytesIO(json.dumps({"jobs": rows}).encode())
            jobs = jooble_search("synthetic-key", "Senior DevOps Engineer", "United Arab Emirates")
        outbound = opener.return_value.open.call_args.args[0]
        self.assertEqual(outbound.get_method(), "POST")
        self.assertEqual(json.loads(outbound.data), {"keywords": "Senior DevOps Engineer", "location": "United Arab Emirates"})
        self.assertEqual(len(jobs), 2)
        self.assertEqual(jobs[0]["description"], "Kubernetes and Terraform")
        self.assertEqual(jobs[0]["source"], "Jooble")
        self.assertEqual(jobs[1]["location"], "United Arab Emirates")

    def test_upstream_errors_do_not_expose_the_api_key(self):
        with patch("job_search.request.build_opener") as opener:
            opener.return_value.open.side_effect = HTTPError(
                "https://jooble.org/api/synthetic-secret", 429, "Limit reached", {}, None)
            with self.assertRaises(JobSearchError) as caught:
                jooble_search("synthetic-secret", "DevOps", "Dubai")
        self.assertIn("search limit", str(caught.exception))
        self.assertNotIn("synthetic-secret", str(caught.exception))
