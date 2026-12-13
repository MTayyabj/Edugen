"""Verify Google-issued ID tokens before using them to authenticate a learner."""

from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request
from google.oauth2 import id_token
from requests.exceptions import RequestException


class GoogleIdentityUnavailable(Exception):
    """Google's signing keys could not be reached to validate an ID token."""


def verify_google_id_token(token: str, allowed_client_ids: list[str]) -> dict:
    if not allowed_client_ids:
        raise GoogleIdentityUnavailable("Google sign-in is not configured on the server")

    try:
        claims = id_token.verify_oauth2_token(token, Request())
    except ValueError as exc:
        raise ValueError("Invalid Google ID token") from exc
    except (GoogleAuthError, RequestException) as exc:
        raise GoogleIdentityUnavailable("Google token verification is temporarily unavailable") from exc

    audience = claims.get("aud")
    if not isinstance(audience, str) or audience not in allowed_client_ids:
        raise ValueError("Google ID token was issued for an unrecognized client")
    if claims.get("email_verified") not in (True, "true"):
        raise ValueError("Google account email is not verified")
    if not claims.get("sub") or not claims.get("email"):
        raise ValueError("Google ID token is missing account identity claims")
    return claims
