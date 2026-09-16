from __future__ import annotations

from flask import Blueprint, current_app, render_template

from ..errors import NotFoundError

bp = Blueprint("web", __name__)


def _services():
    return current_app.extensions["planning_poker"]


@bp.get("/")
def home():
    _services().rooms.purge_expired()
    return render_template("home.html", error=None)


@bp.get("/r/<room_id>")
def room_page(room_id):
    try:
        _services().rooms.get(room_id, touch=False)
    except NotFoundError as exc:
        return render_template("home.html", error=exc.message), 404
    return render_template("room.html", room_id=room_id)


@bp.get("/archives")
def archives_page():
    return render_template("archives.html")
