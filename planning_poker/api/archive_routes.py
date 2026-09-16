from __future__ import annotations

from flask import Blueprint, g, jsonify

from .guards import require_session, services

bp = Blueprint("archive_api", __name__, url_prefix="/api/archives")


@bp.get("")
@require_session
def list_archives():
    """Only rooms where this e-mail has ever been an admin."""
    return jsonify({"archives": services().archive.list_for_admin(g.email)})


@bp.get("/<room_id>")
@require_session
def get_archive(room_id):
    return jsonify(services().archive.get_for_admin(room_id, g.email))
