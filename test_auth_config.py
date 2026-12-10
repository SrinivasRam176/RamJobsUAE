import unittest
from unittest.mock import Mock, patch

from streamlit.testing.v1 import AppTest

from auth_config import AuthConfigurationError, check_oauth_dependencies, validate_google_settings

CALLBACK = "https://ramjobsuae.streamlit.app/oauth2callback"
SECRET_MARKER = "test-marker-that-must-stay-private"


def sample_secrets(layout=None):
    credentials = {
        "client_id": "sample.apps.googleusercontent.com",
        "client_secret": SECRET_MARKER,
        "server_metadata_url": "https://accounts.google.com/.well-known/openid-configuration",
    }
    auth = {"redirect_uri": CALLBACK, "cookie_secret": "a-long-synthetic-cookie-secret-for-tests"}
    auth.update({layout: credentials} if layout else credentials)
    return {"owner": {"email": "Owner@example.com"}, "auth": auth}


class AuthConfigTests(unittest.TestCase):
    def test_flat_named_and_explicit_default_provider(self):
        for layout, expected in ((None, None), ("google", "google"), ("default", None)):
            with self.subTest(layout=layout):
                self.assertEqual(validate_google_settings(sample_secrets(layout)), ("owner@example.com", expected))

    def test_auth_route_dependencies_import(self):
        check_oauth_dependencies()

    def test_reports_setting_names_without_exposing_values(self):
        settings = sample_secrets("google")
        settings["auth"]["google"]["server_metadata_url"] += "/" + SECRET_MARKER
        with self.assertRaises(AuthConfigurationError) as caught:
            validate_google_settings(settings)
        self.assertIn("[auth.google]", str(caught.exception))
        self.assertNotIn(SECRET_MARKER, str(caught.exception))

    def test_invalid_callbacks(self):
        for uri in ("http://ramjobsuae.streamlit.app/oauth2callback", CALLBACK + "/",
                    CALLBACK + "?key=private", "https://user:password@example.org/oauth2callback",
                    "https://example.org:abc/oauth2callback"):
            with self.subTest(uri=uri):
                settings = sample_secrets()
                settings["auth"]["redirect_uri"] = uri
                with self.assertRaisesRegex(AuthConfigurationError, "redirect_uri"):
                    validate_google_settings(settings)

    def test_missing_malformed_and_placeholder_fields(self):
        cases = (
            ({"owner": {"email": "invalid"}}, "owner email"),
            ({"auth": ["invalid"]}, r"\[auth\]"),
            ({"auth": {**sample_secrets()["auth"], "cookie_secret": "short"}}, "cookie_secret"),
            ({"auth": {**sample_secrets()["auth"], "client_secret": "YOUR_GOOGLE_OAUTH_CLIENT_SECRET"}},
             "client_secret"),
        )
        for override, field in cases:
            with self.subTest(field=field), self.assertRaisesRegex(AuthConfigurationError, field):
                validate_google_settings({**sample_secrets(), **override})


class AuthDashboardTests(unittest.TestCase):
    def test_incomplete_setup_and_unreadable_secrets_keep_dashboard_private(self):
        for secrets in ({}, {"owner": {"email": "owner@example.com"}},
                        Mock(get=Mock(side_effect=FileNotFoundError(SECRET_MARKER)))):
            with patch("streamlit.secrets", secrets):
                app = AppTest.from_file("app.py").run()
                self.assertEqual(len(app.exception), 0)
                self.assertTrue(app.error)
                self.assertNotIn(SECRET_MARKER, app.error[0].value)
                self.assertFalse(app.button)
                self.assertFalse(app.get("file_uploader"))

    def test_dashboard_rejects_other_and_unverified_users(self):
        for email, verified in (("other@example.com", True), ("owner@example.com", False)):
            with self.subTest(email=email, verified=verified), \
                    patch("streamlit.secrets", sample_secrets()), \
                    patch("streamlit.user", {"is_logged_in": True, "email": email, "email_verified": verified}):
                app = AppTest.from_file("app.py").run()
                self.assertEqual(len(app.exception), 0)
                self.assertIn("verified Google account", app.error[0].value)
                self.assertFalse(app.get("file_uploader"))

    def test_missing_http_client_is_reported_before_login(self):
        with patch("streamlit.secrets", sample_secrets()), \
                patch("auth_config.import_module", side_effect=ModuleNotFoundError(SECRET_MARKER)), \
                self.assertLogs(level="ERROR") as logs:
            app = AppTest.from_file("app.py").run()
        self.assertFalse(app.exception)
        self.assertFalse(app.button)
        self.assertIn("deployment dependencies", app.error[0].value)
        self.assertNotIn(SECRET_MARKER, str(app.error[0].value))
        self.assertNotIn(SECRET_MARKER, " ".join(logs.output))
        self.assertFalse(app.get("file_uploader"))

    def test_login_receives_correct_provider_and_redacts_errors(self):
        for layout, expected in ((None, None), ("google", "google")):
            with self.subTest(layout=layout), patch("streamlit.secrets", sample_secrets(layout)), \
                    patch("streamlit.login", side_effect=RuntimeError(SECRET_MARKER)) as login:
                app = AppTest.from_file("app.py").run()
                self.assertEqual(app.button[0].label, "Sign in with Google")
                with self.assertLogs(level="ERROR") as logs:
                    app.button[0].click().run()
                login.assert_called_once_with(expected)
                self.assertFalse(app.exception)
                self.assertIn("could not start", app.error[0].value)
                self.assertNotIn(SECRET_MARKER, str(app.error[0].value))
                self.assertNotIn(SECRET_MARKER, " ".join(logs.output))
                self.assertFalse(app.get("file_uploader"))
