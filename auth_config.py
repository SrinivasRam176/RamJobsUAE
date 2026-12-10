"""Validate the settings consumed by Streamlit's Google sign-in."""

import re
from collections.abc import Mapping
from importlib import import_module
from urllib.parse import urlsplit

GOOGLE_METADATA_URL = "https://accounts.google.com/.well-known/openid-configuration"
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


class AuthConfigurationError(ValueError):
    """A configuration error whose message contains setting names only."""


def _table(value, name):
    if not isinstance(value, Mapping):
        raise AuthConfigurationError(f"Add the [{name}] table in Streamlit Secrets.")
    return value


def _required(table, field, section):
    value = table.get(field)
    if (not isinstance(value, str) or not value.strip()
            or value != value.strip() or value.startswith("YOUR_")):
        raise AuthConfigurationError(f"Set a valid {field} in [{section}] in Streamlit Secrets.")
    return value


def _valid_callback(value):
    try:
        url = urlsplit(value)
        # Reading port also rejects malformed port numbers.
        port = url.port
    except ValueError:
        return False
    secure_origin = url.scheme == "https" or (
        url.scheme == "http" and url.hostname in LOOPBACK_HOSTS
    )
    return bool(
        secure_origin and url.hostname and port != 0 and url.username is None and url.password is None
        and url.path.endswith("/oauth2callback") and "?" not in value and "#" not in value
        and not any(character.isspace() or ord(character) < 32 for character in value)
    )


def validate_google_settings(secrets):
    """Return the normalized owner email and the Streamlit provider argument."""
    owner = _table(secrets.get("owner"), "owner")
    email = _required(owner, "email", "owner").casefold()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise AuthConfigurationError("Set a valid owner email in [owner] in Streamlit Secrets.")

    auth = _table(secrets.get("auth"), "auth")
    redirect = _required(auth, "redirect_uri", "auth")
    if not _valid_callback(redirect):
        raise AuthConfigurationError(
            "Set redirect_uri in [auth] to the HTTPS app URL followed by /oauth2callback."
        )
    if len(_required(auth, "cookie_secret", "auth")) < 32:
        raise AuthConfigurationError("Use a random cookie_secret of at least 32 characters in [auth].")

    provider = "google" if "google" in auth else None
    section = "auth"
    credentials = auth
    named_section = provider or "default"
    if named_section in auth:
        section = f"auth.{named_section}"
        credentials = _table(auth[named_section], section)
    _required(credentials, "client_id", section)
    _required(credentials, "client_secret", section)
    if _required(credentials, "server_metadata_url", section) != GOOGLE_METADATA_URL:
        raise AuthConfigurationError(f"Use Google's OpenID discovery URL for server_metadata_url in [{section}].")

    return email, provider


def check_oauth_dependencies():
    # Import the integration Streamlit's HTTP login route actually needs.
    # Importing just authlib does not detect a missing HTTP client.
    import_module("authlib.integrations.starlette_client")
