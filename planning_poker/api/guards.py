from __future__ import annotations

from functools import wraps
from typing import Optional

from flask import current_app, g, request

from ..errors import ValidationError


def services():
    return current_app.extensions["planning_poker"]


def session_token() -> Optional[str]:
    header = request.headers.get("Authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip() or None
    return (request.headers.get("X-Session-Token")
            or request.args.get("session_token") or "").strip() or None


def require_session(view):
    """Populate g.identity / g.email from the OTP-verified session token."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        identity = services().auth.identity_for_token(session_token())
        g.identity = identity
        g.email = identity["email"]
        return view(*args, **kwargs)
    return wrapper


def json_body() -> dict:
    data = request.get_json(silent=True)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValidationError("Malformed request body.")
    return data
