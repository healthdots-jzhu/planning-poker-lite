from __future__ import annotations

from flask import Blueprint, g, jsonify, url_for

from ..api.schemas import room_state
from .guards import json_body, require_session, services

bp = Blueprint("rooms_api", __name__, url_prefix="/api")


def _state(room):
    svc = services()
    me = room.participant(g.email)
    url = url_for("web.room_page", room_id=room.id, _external=True)
    return room_state(room, me, svc.config, url)


# --- rooms ----------------------------------------------------------------

@bp.post("/rooms")
@require_session
def create_room():
    body = json_body()
    room = services().rooms.create_room(body.get("room_name", ""), g.email)
    return jsonify({"room_id": room.id, "room_name": room.name,
                    "url": url_for("web.room_page", room_id=room.id, _external=True)}), 201


@bp.get("/rooms/<room_id>")
def room_exists(room_id):
    room = services().rooms.get(room_id, touch=False)
    return jsonify({"room_id": room.id, "room_name": room.name})


@bp.get("/r/<room_id>/info")
@require_session
def room_info(room_id):
    return jsonify(services().rooms.info(room_id, g.email))


# --- participation --------------------------------------------------------

@bp.post("/r/<room_id>/join")
@require_session
def join(room_id):
    room = services().rooms.join(room_id, g.email, json_body().get("name", ""))
    return jsonify(_state(room))


@bp.get("/r/<room_id>/state")
@require_session
def state(room_id):
    svc = services()
    room = svc.rooms.get(room_id)
    if room.participant(g.email):
        svc.rooms.require_participant(room, g.email)
    return jsonify(_state(room))


@bp.post("/r/<room_id>/vote")
@require_session
def vote(room_id):
    room = services().rooms.vote(room_id, g.email, str(json_body().get("value")))
    return jsonify(_state(room))


@bp.post("/r/<room_id>/note")
@require_session
def note(room_id):
    room = services().rooms.set_note(room_id, g.email, json_body().get("note", ""))
    return jsonify(_state(room))


@bp.post("/r/<room_id>/leave")
@require_session
def leave(room_id):
    services().rooms.leave(room_id, g.email)
    return jsonify({"ok": True})


# --- admin ----------------------------------------------------------------

@bp.post("/r/<room_id>/task")
@require_session
def task(room_id):
    body = json_body()
    room = services().rooms.set_task(room_id, g.email,
                                     body.get("title", ""), body.get("description", ""))
    return jsonify(_state(room))


@bp.post("/r/<room_id>/reveal")
@require_session
def reveal(room_id):
    room = services().rooms.set_revealed(room_id, g.email,
                                         bool(json_body().get("revealed", True)))
    return jsonify(_state(room))


@bp.post("/r/<room_id>/close")
@require_session
def close(room_id):
    room, receipt = services().rooms.close_round(
        room_id, g.email, json_body().get("final_estimate", ""))
    payload = _state(room)
    payload["archive"] = receipt
    return jsonify(payload)


@bp.post("/r/<room_id>/new-round")
@require_session
def new_round(room_id):
    room = services().rooms.new_round(room_id, g.email)
    return jsonify(_state(room))


@bp.post("/r/<room_id>/transfer-admin")
@require_session
def transfer_admin(room_id):
    room = services().rooms.transfer_admin(room_id, g.email,
                                           str(json_body().get("participant_id", "")))
    return jsonify(_state(room))


@bp.post("/r/<room_id>/settings")
@require_session
def settings(room_id):
    room = services().rooms.update_settings(room_id, g.email, json_body())
    return jsonify(_state(room))
