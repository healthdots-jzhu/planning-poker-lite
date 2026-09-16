from __future__ import annotations

from flask import Blueprint, g, jsonify

from .guards import json_body, require_session, services, session_token

bp = Blueprint("auth_api", __name__, url_prefix="/api/auth")


@bp.post("/request-code")
def request_code():
    body = json_body()
    result = services().auth.request_code(body.get("email", ""),
                                          context=body.get("context", ""))
    return jsonify(result)


@bp.post("/verify")
def verify():
    body = json_body()
    result = services().auth.verify_code(body.get("email", ""), body.get("code", ""))
    return jsonify(result)


@bp.get("/me")
@require_session
def me():
    return jsonify({"identity": services().auth.public_identity(g.identity)})


@bp.post("/logout")
def logout():
    services().auth.logout(session_token())
    return jsonify({"ok": True})
