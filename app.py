"""
Planning Poker — Fibonacci story point estimation.

  * Rooms: create at "/", share /r/<room-id>. The CREATOR is the admin and may
    transfer the role; there is no automatic promotion.
  * Identity = per-tab token, reconciled by participant name on re-join.
  * Hesitation analytics: adjacent-card switch after >= 5s of re-thinking.
  * Votes of people who left are kept in the statistics.
  * Each closed round is archived into ONE markdown file per room:
        history/<YYYY-MM-DD>_room-<room-id>.md
    written atomically (temp file + os.replace) and idempotently.
  * The archive is readable only by the room admin, inside the room page.

Run:  pip install flask && python app.py   ->   http://localhost:5000
"""

import os
import re
import uuid
import string
import random
import secrets
import tempfile
import threading
import statistics
from datetime import datetime, timedelta, date

from flask import Flask, request, jsonify, render_template, abort, url_for

# --------------------------------------------------------------------------- #
# Config
# --------------------------------------------------------------------------- #

FIB_CARDS = ["0", "1", "2", "3", "5", "8", "13", "21", "34", "55", "89", "?"]
NUMERIC_CARDS = [c for c in FIB_CARDS if c != "?"]

HESITATION_THRESHOLD_SEC = 5.0      # "after 5 seconds of re-thinking"
OFFLINE_AFTER_SEC = 25              # no heartbeat -> offline (vote KEPT)
DEFAULT_TTL_HOURS = 24              # admin-configurable per room; 0 = never
TTL_CHOICES = [1, 4, 8, 24, 72, 168, 0]

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
HISTORY_DIR = os.path.join(BASE_DIR, "history")

app = Flask(__name__)
LOCK = threading.RLock()
ROOMS = {}                          # room_id -> room dict


# --------------------------------------------------------------------------- #
# Model
# --------------------------------------------------------------------------- #

def make_room_id():
    alphabet = string.ascii_lowercase + string.digits
    while True:
        rid = "-".join("".join(random.choices(alphabet, k=4)) for _ in range(3))
        if rid not in ROOMS:
            return rid


def new_room(rid, name, creator_token):
    now = datetime.now()
    return {
        "id": rid,
        "name": name.strip()[:80] or "Estimation session",
        "creator_token": creator_token,
        "ttl_hours": DEFAULT_TTL_HOURS,
        "created_at": now,
        "touched_at": now,
        # ONE archive file per room, fixed for the room's whole life
        "history_file": f"{now.strftime('%Y-%m-%d')}_room-{rid}.md",
        "round": 1,
        "task_title": "",
        "task_description": "",
        "revealed": False,
        "closed": False,
        "final_estimate": "",
        "round_started_at": now,
        "users": {},                # token -> user
        "activity": [],             # audit trail of the current round
        "rounds_saved": 0,
    }


def new_user(token, name, is_admin):
    now = datetime.now()
    return {
        "token": token,
        "id": uuid.uuid4().hex[:8],     # opaque id used by the UI (never a name)
        "name": name,
        "is_admin": is_admin,
        "joined_at": now,
        "last_seen": now,
        "online": True,
        "vote": None,
        "vote_ts": None,
        "note": "",
        "click_history": [],
        "hesitations": [],
        "change_count": 0,
    }


def room_expired(room):
    ttl = room["ttl_hours"]
    if not ttl:                                     # 0 == never expires
        return False
    return datetime.now() - room["touched_at"] > timedelta(hours=ttl)


def gc_rooms():
    for rid in [r for r, room in ROOMS.items() if room_expired(room)]:
        ROOMS.pop(rid, None)


def get_room(rid, touch=True):
    room = ROOMS.get(rid)
    if room is None:
        abort(404, description=f"Room “{rid}” does not exist. "
                               f"Check the key, or create a new room.")
    if room_expired(room):
        ROOMS.pop(rid, None)
        abort(404, description=f"Room “{rid}” expired after "
                               f"{room['ttl_hours']}h of inactivity.")
    if touch:
        room["touched_at"] = datetime.now()
    return room


def get_token():
    t = (request.headers.get("X-Poker-Token")
         or request.args.get("token") or "").strip()
    return t or None


def current_user(room):
    """Identity comes from the per-tab token header — never from a cookie."""
    u = room["users"].get(get_token() or "")
    if u:
        u["last_seen"] = datetime.now()
        u["online"] = True
    return u


def find_by_name(room, name):
    key = name.strip().casefold()
    for u in room["users"].values():
        if u["name"].casefold() == key:
            return u
    return None


def log(room, who, action, detail=""):
    room["activity"].append({"ts": datetime.now(), "user": who,
                             "action": action, "detail": str(detail)})


def refresh_presence(room):
    """Mark stale users offline. Never delete them (their vote must survive)
    and never re-assign the admin role automatically."""
    now = datetime.now()
    for u in room["users"].values():
        if u["online"] and (now - u["last_seen"]).total_seconds() > OFFLINE_AFTER_SEC:
            u["online"] = False
            log(room, u["name"], "disconnected", "vote kept in the statistics")


def admin_user(room):
    return next((u for u in room["users"].values() if u["is_admin"]), None)


# --------------------------------------------------------------------------- #
# Hesitation detection
# --------------------------------------------------------------------------- #

def adjacent(a, b):
    if a == "?" or b == "?" or a == b:
        return False
    try:
        return abs(NUMERIC_CARDS.index(a) - NUMERIC_CARDS.index(b)) == 1
    except ValueError:
        return False


def register_click(user, value):
    """previous card -> adjacent card, switched >= threshold later = hesitation."""
    now = datetime.now()
    hesitation = None
    if user["click_history"]:
        prev = user["click_history"][-1]
        gap = (now - prev["ts"]).total_seconds()
        if prev["value"] != value:
            user["change_count"] += 1
            if adjacent(prev["value"], value) and gap >= HESITATION_THRESHOLD_SEC:
                pair = tuple(sorted((prev["value"], value), key=NUMERIC_CARDS.index))
                hesitation = {"pair": pair, "gap": round(gap, 1), "ts": now}
                user["hesitations"].append(hesitation)
    user["click_history"].append({"value": value, "ts": now})
    user["vote"] = value
    user["vote_ts"] = now
    return hesitation


def hesitation_summary(room):
    buckets = {}
    for u in room["users"].values():
        counted = set()
        for h in u["hesitations"]:
            key = f"{h['pair'][0]} / {h['pair'][1]}"
            e = buckets.setdefault(key, {"people": set(), "events": 0, "gaps": []})
            e["events"] += 1
            e["gaps"].append(h["gap"])
            if key not in counted:
                e["people"].add(u["name"])
                counted.add(key)
    out = [{
        "pair": k,
        "people_count": len(v["people"]),
        "people": sorted(v["people"]),
        "events": v["events"],
        "avg_rethink_sec": round(sum(v["gaps"]) / len(v["gaps"]), 1),
        "max_rethink_sec": max(v["gaps"]),
    } for k, v in buckets.items()]
    out.sort(key=lambda x: (-x["people_count"], -x["events"]))
    return out


# --------------------------------------------------------------------------- #
# Results  (no "suggested" value: the team decides, the tool does not)
# --------------------------------------------------------------------------- #

def build_results(room):
    users = list(room["users"].values())
    votes = [u["vote"] for u in users if u["vote"]]
    numeric = [int(v) for v in votes if v != "?"]

    dist = {}
    for v in votes:
        dist[v] = dist.get(v, 0) + 1

    consensus = (str(numeric[0])
                 if numeric and len(set(numeric)) == 1 and "?" not in votes
                 else None)

    return {
        "participants": len(users),
        "votes_cast": len(votes),
        "distribution": [{"value": c, "count": dist[c]} for c in FIB_CARDS if c in dist],
        "min": str(min(numeric)) if numeric else None,
        "max": str(max(numeric)) if numeric else None,
        "average": round(statistics.mean(numeric), 2) if numeric else None,
        "median": statistics.median(numeric) if numeric else None,
        "consensus": consensus,
        "unknowns": dist.get("?", 0),
        "hesitations": hesitation_summary(room),
        "notes": [{"name": u["name"], "vote": u["vote"] or "-",
                   "note": u["note"].strip(), "online": u["online"]}
                  for u in sorted(users, key=lambda x: x["name"])
                  if u["note"].strip()],
    }


def public_state(room, me):
    refresh_presence(room)
    show = room["revealed"] or room["closed"]
    results = build_results(room)
    admin = admin_user(room)
    is_admin = bool(me and me["is_admin"])

    participants = [{
        "id": u["id"],
        "name": u["name"],
        "is_admin": u["is_admin"],
        "is_me": bool(me and u["token"] == me["token"]),
        "online": u["online"],
        "has_voted": u["vote"] is not None,
        "vote": u["vote"] if show else None,
        "changes": u["change_count"],
        "hesitation_count": len(u["hesitations"]),
        "has_note": bool(u["note"].strip()),
    } for u in sorted(room["users"].values(), key=lambda x: x["joined_at"])]

    return {
        "room_id": room["id"],
        "room_name": room["name"],
        "room_url": url_for("room_page", room_id=room["id"], _external=True),
        "ttl_hours": room["ttl_hours"],
        "ttl_choices": TTL_CHOICES,
        "archive_file": room["history_file"] if is_admin else None,
        "rounds_saved": room["rounds_saved"],
        "admin_name": admin["name"] if admin else None,
        "admin_online": bool(admin and admin["online"]),
        "round": room["round"],
        "task_title": room["task_title"],
        "task_description": room["task_description"],
        "revealed": room["revealed"],
        "closed": room["closed"],
        "final_estimate": room["final_estimate"],
        "cards": FIB_CARDS,
        "hesitation_threshold": int(HESITATION_THRESHOLD_SEC),
        "participants": participants,
        "me": None if not me else {
            "id": me["id"],
            "name": me["name"],
            "is_admin": me["is_admin"],
            "vote": me["vote"],
            "note": me["note"],
            "hesitations": [{"pair": f"{h['pair'][0]} / {h['pair'][1]}", "gap": h["gap"]}
                            for h in me["hesitations"]],
        },
        "results": results if show else None,
        # audit trail: admin only
        "activity": ([{"ts": a["ts"].strftime("%H:%M:%S"), "user": a["user"],
                       "action": a["action"], "detail": a["detail"]}
                      for a in room["activity"][-80:]][::-1] if is_admin else None),
    }


# --------------------------------------------------------------------------- #
# Markdown persistence — one file per room, atomic + idempotent
# --------------------------------------------------------------------------- #

def md_cell(text):
    s = "" if text is None else str(text)
    s = s.replace("|", "\\|")
    s = re.sub(r"\s*\n\s*", " ", s).strip()
    return s or "—"


def round_marker(room):
    return f"<!-- round-id: {room['id']}:{room['round']} -->"


def build_file_header(room):
    return "\n".join([
        f"# Story Point Estimation — {md_cell(room['name'])}",
        "",
        f"- **Room key:** `{room['id']}`",
        f"- **Created:** {room['created_at'].strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        "---",
        "",
    ])


def build_round_markdown(room, final_estimate, closed_at):
    res = build_results(room)
    minutes = round((closed_at - room["round_started_at"]).total_seconds() / 60, 1)

    L = [round_marker(room), "",
         f"## Round {room['round']} — {room['task_title'] or 'Untitled task'}",
         "",
         f"- **Opened:** {room['round_started_at'].strftime('%Y-%m-%d %H:%M:%S')}",
         f"- **Closed:** {closed_at.strftime('%Y-%m-%d %H:%M:%S')}  (duration {minutes} min)",
         "- **Participants ({}):** {}".format(
             res["participants"],
             ", ".join(u["name"]
                       + (" *(admin)*" if u["is_admin"] else "")
                       + ("" if u["online"] else " *(left)*")
                       for u in room["users"].values()) or "—"),
         "",
         "### Task description",
         "",
         room["task_description"].strip() or "_No description provided._",
         "",
         "### Result",
         "",
         f"- **Final agreed estimate (recorded by the admin):** `{final_estimate}`",
         f"- **Unanimous consensus:** `{res['consensus'] or 'no'}`",
         "- **Supporting statistics — min / median / average / max:** {} / {} / {} / {}".format(
             res["min"] or "-",
             res["median"] if res["median"] is not None else "-",
             res["average"] if res["average"] is not None else "-",
             res["max"] or "-"),
         f"- **Votes cast:** {res['votes_cast']} of {res['participants']}"
         + (f" (unsure '?' = {res['unknowns']})" if res["unknowns"] else ""),
         "",
         "#### Vote distribution",
         "",
         "| Points | Votes |",
         "| --- | --- |"]
    for d in res["distribution"]:
        L.append(f"| {d['value']} | {'*' * d['count']} {d['count']} |")
    L.append("")

    L += ["#### Individual votes & justification", "",
          "| Participant | Vote | Changes | Hesitations | Present at close | Note |",
          "| --- | --- | --- | --- | --- | --- |"]
    for u in sorted(room["users"].values(), key=lambda x: x["name"]):
        L.append("| {} | {} | {} | {} | {} | {} |".format(
            md_cell(u["name"]), u["vote"] or "—", u["change_count"],
            len(u["hesitations"]), "yes" if u["online"] else "no",
            md_cell(u["note"])))
    L.append("")

    L += [f"#### Hesitation analysis (adjacent-card switch after "
          f"{int(HESITATION_THRESHOLD_SEC)}s or more of re-thinking)", ""]
    if res["hesitations"]:
        L += ["| Between | People | Occurrences | Avg re-think | Max re-think | Who |",
              "| --- | --- | --- | --- | --- | --- |"]
        for h in res["hesitations"]:
            L.append("| {} | {} | {} | {}s | {}s | {} |".format(
                h["pair"], h["people_count"], h["events"],
                h["avg_rethink_sec"], h["max_rethink_sec"],
                md_cell(", ".join(h["people"]))))
    else:
        L.append("_No hesitation detected._")
    L.append("")

    L += ["#### Activity audit trail", "",
          "| Time | User | Action | Detail |", "| --- | --- | --- | --- |"]
    for a in room["activity"]:
        L.append("| {} | {} | {} | {} |".format(
            a["ts"].strftime("%H:%M:%S"), md_cell(a["user"]),
            md_cell(a["action"]), md_cell(a["detail"])))
    L += ["", "---", ""]
    return "\n".join(L)


def _atomic_write(path, content):
    """Write `content` to `path` atomically: temp file in the same directory,
    fsync, os.replace, then fsync the directory."""
    directory = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".tmp-", suffix=".md")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)               # atomic on POSIX and Windows
        tmp = None
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass
    try:
        dfd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except (OSError, AttributeError):
        pass                                # not supported on some platforms


def save_round_markdown(room, final_estimate, closed_at):
    """
    Archive the round into the room's own file.
    Atomic (temp + replace) and idempotent (a round is never written twice).
    Raises OSError on failure -> the caller keeps the round open.
    """
    os.makedirs(HISTORY_DIR, exist_ok=True)
    path = os.path.join(HISTORY_DIR, room["history_file"])

    existing = ""
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            existing = f.read()

    if round_marker(room) in existing:          # a previous attempt succeeded
        return path, True                       # (already_saved)

    header = "" if existing else build_file_header(room)
    _atomic_write(path, existing + header
                  + build_round_markdown(room, final_estimate, closed_at))
    return path, False


# --------------------------------------------------------------------------- #
# Errors
# --------------------------------------------------------------------------- #

@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
def api_error(e):
    msg = getattr(e, "description", str(e))
    if request.path.startswith("/api/"):
        return jsonify({"error": msg}), e.code
    return render_template("home.html", error=msg, ttl_choices=TTL_CHOICES), e.code


@app.errorhandler(500)
def api_error_500(e):
    app.logger.exception("server error")
    msg = getattr(e, "description", None) or "Internal server error."
    if request.path.startswith("/api/"):
        return jsonify({"error": msg}), 500
    return msg, 500


# --------------------------------------------------------------------------- #
# Pages
# --------------------------------------------------------------------------- #

@app.get("/")
def home():
    with LOCK:
        gc_rooms()
    return render_template("home.html", error=None, ttl_choices=TTL_CHOICES)


@app.get("/r/<room_id>")
def room_page(room_id):
    with LOCK:
        room = ROOMS.get(room_id)
        if room is None or room_expired(room):
            if room is not None:
                ROOMS.pop(room_id, None)
                msg = (f"Room “{room_id}” expired after {room['ttl_hours']}h "
                       f"of inactivity.")
            else:
                msg = (f"Room “{room_id}” does not exist (or the server was "
                       f"restarted). Create a new room or check the key.")
            return render_template("home.html", error=msg,
                                   ttl_choices=TTL_CHOICES), 404
    return render_template("room.html")


# --------------------------------------------------------------------------- #
# API — tokens & rooms
# --------------------------------------------------------------------------- #

@app.get("/api/token")
def api_token():
    return jsonify({"token": secrets.token_urlsafe(18)})


@app.post("/api/rooms")
def api_create_room():
    data = request.json or {}
    token = (data.get("token") or "").strip() or secrets.token_urlsafe(18)
    with LOCK:
        gc_rooms()
        rid = make_room_id()
        room = new_room(rid, data.get("room_name", ""), token)
        ROOMS[rid] = room
        log(room, "system", "room-created", rid)
    return jsonify({"room_id": rid, "token": token,
                    "url": url_for("room_page", room_id=rid, _external=True)})


@app.get("/api/rooms/<room_id>")
def api_room_exists(room_id):
    with LOCK:
        room = get_room(room_id, touch=False)
        return jsonify({"room_id": room["id"], "room_name": room["name"]})


@app.get("/api/r/<room_id>/info")
def api_room_info(room_id):
    """Used by the join screen, before the user has a participant slot."""
    with LOCK:
        room = get_room(room_id, touch=False)
        refresh_presence(room)
        token = get_token()
        admin = admin_user(room)
        existing = room["users"].get(token or "")
        return jsonify({
            "room_id": room["id"],
            "room_name": room["name"],
            "is_creator": bool(token and token == room["creator_token"]),
            "creator_claimed": any(u["token"] == room["creator_token"]
                                   for u in room["users"].values()),
            "admin_name": admin["name"] if admin else None,
            "participant_count": len(room["users"]),
            "my_name": existing["name"] if existing else None,
        })


# --------------------------------------------------------------------------- #
# API — room actions
# --------------------------------------------------------------------------- #

def require_me(room):
    me = current_user(room)
    if not me:
        abort(403, description="You are not in this room — please join again.")
    return me


def require_admin(room):
    me = require_me(room)
    if not me["is_admin"]:
        abort(403, description="Only the admin can do that.")
    return me


def require_open(room):
    if room["closed"]:
        abort(400, description="This round is closed. The admin must start a new round.")


@app.post("/api/r/<room_id>/join")
def api_join(room_id):
    name = ((request.json or {}).get("name") or "").strip()[:40]
    token = get_token()
    if not name:
        abort(400, description="Please enter your name.")
    if not token:
        abort(400, description="Missing session token — please reload the page.")

    with LOCK:
        room = get_room(room_id)
        refresh_presence(room)

        me = room["users"].get(token)
        if me is None:
            # Reconcile by name: same person coming back in a new tab/browser.
            same_name = find_by_name(room, name)
            if same_name is not None:
                room["users"].pop(same_name["token"], None)
                same_name["token"] = token
                room["users"][token] = same_name
                me = same_name
                me["online"] = True
                me["last_seen"] = datetime.now()
                log(room, me["name"], "rejoined",
                    "reconnected" + (" as admin" if me["is_admin"] else ""))
            else:
                is_creator = (token == room["creator_token"]
                              and admin_user(room) is None)
                me = new_user(token, name, is_admin=is_creator)
                room["users"][token] = me
                log(room, name, "joined",
                    "as admin (room creator)" if is_creator else "as voter")
        else:
            if me["name"] != name:
                if find_by_name(room, name) not in (None, me):
                    abort(400, description="That name is already taken in this room.")
                log(room, me["name"], "renamed", name)
                me["name"] = name
            me["online"] = True
            me["last_seen"] = datetime.now()

        return jsonify(public_state(room, me))


@app.get("/api/r/<room_id>/state")
def api_state(room_id):
    with LOCK:
        room = get_room(room_id)
        return jsonify(public_state(room, current_user(room)))


@app.post("/api/r/<room_id>/task")
def api_task(room_id):
    data = request.json or {}
    with LOCK:
        room = get_room(room_id)
        me = require_admin(room)
        require_open(room)
        room["task_title"] = (data.get("title") or "").strip()[:200]
        room["task_description"] = (data.get("description") or "").strip()[:8000]
        log(room, me["name"], "set-task", room["task_title"] or "(no title)")
        return jsonify(public_state(room, me))


@app.post("/api/r/<room_id>/vote")
def api_vote(room_id):
    value = str((request.json or {}).get("value"))
    with LOCK:
        room = get_room(room_id)
        me = require_me(room)
        require_open(room)
        if value not in FIB_CARDS:
            abort(400, description="Invalid card.")
        hes = register_click(me, value)
        log(room, me["name"], "vote", value)
        if hes:
            log(room, me["name"], "hesitation",
                f"{hes['pair'][0]} / {hes['pair'][1]} after {hes['gap']}s")
        return jsonify(public_state(room, me))


@app.post("/api/r/<room_id>/note")
def api_note(room_id):
    with LOCK:
        room = get_room(room_id)
        me = require_me(room)
        require_open(room)
        me["note"] = ((request.json or {}).get("note") or "")[:3000]
        log(room, me["name"], "note", me["note"][:80])
        return jsonify(public_state(room, me))


@app.post("/api/r/<room_id>/reveal")
def api_reveal(room_id):
    want = bool((request.json or {}).get("revealed", True))
    with LOCK:
        room = get_room(room_id)
        me = require_admin(room)
        require_open(room)
        room["revealed"] = want
        log(room, me["name"], "reveal" if want else "hide", "")
        return jsonify(public_state(room, me))


@app.post("/api/r/<room_id>/close")
def api_close(room_id):
    """A final agreed estimate is mandatory. Archive first, then lock."""
    final = str((request.json or {}).get("final_estimate") or "").strip()
    with LOCK:
        room = get_room(room_id)
        me = require_admin(room)
        if room["closed"]:
            abort(400, description="This round is already closed.")
        if not final:
            abort(400, description="Record the team's final agreed estimate "
                                   "before closing the round.")
        if final not in FIB_CARDS:
            abort(400, description="The final estimate must be a Fibonacci card.")

        closed_at = datetime.now()
        log(room, me["name"], "closed-round", f"final agreed estimate = {final}")
        try:
            path, already = save_round_markdown(room, final, closed_at)
        except OSError as exc:
            room["activity"].pop()          # roll back the log entry
            app.logger.exception("markdown save failed")
            abort(500, description=f"Could not write the history file "
                                   f"({exc.strerror or exc}). The round is still "
                                   f"OPEN — fix the problem and try again.")

        room["final_estimate"] = final
        room["revealed"] = True
        room["closed"] = True
        room["rounds_saved"] += 1
        log(room, me["name"], "archived",
            os.path.basename(path) + (" (already present)" if already else ""))

        state = public_state(room, me)
        state["saved_to"] = os.path.join("history", os.path.basename(path))
        return jsonify(state)


@app.post("/api/r/<room_id>/new_round")
def api_new_round(room_id):
    with LOCK:
        room = get_room(room_id)
        me = require_admin(room)
        if not room["closed"]:
            abort(400, description="Close the current round first.")
        room["round"] += 1
        room["task_title"] = ""
        room["task_description"] = ""
        room["final_estimate"] = ""
        room["revealed"] = False
        room["closed"] = False
        room["round_started_at"] = datetime.now()
        room["activity"] = []
        for tok in [t for t, u in room["users"].items()
                    if not u["online"] and t != me["token"]]:
            room["users"].pop(tok)
        for u in room["users"].values():
            u.update(vote=None, vote_ts=None, note="", click_history=[],
                     hesitations=[], change_count=0)
        log(room, me["name"], "new-round", f"round {room['round']}")
        return jsonify(public_state(room, me))


@app.post("/api/r/<room_id>/transfer_admin")
def api_transfer_admin(room_id):
    target_id = str((request.json or {}).get("user_id") or "")
    with LOCK:
        room = get_room(room_id)
        me = require_admin(room)
        target = next((u for u in room["users"].values() if u["id"] == target_id), None)
        if target is None:
            abort(400, description="Participant not found.")
        if target["token"] == me["token"]:
            abort(400, description="You are already the admin.")
        me["is_admin"] = False
        target["is_admin"] = True
        log(room, me["name"], "transfer-admin", f"-> {target['name']}")
        return jsonify(public_state(room, me))


@app.post("/api/r/<room_id>/settings")
def api_settings(room_id):
    data = request.json or {}
    with LOCK:
        room = get_room(room_id)
        me = require_admin(room)
        if "ttl_hours" in data:
            try:
                ttl = int(data["ttl_hours"])
            except (TypeError, ValueError):
                abort(400, description="Invalid lifetime value.")
            if ttl not in TTL_CHOICES:
                abort(400, description="Invalid lifetime value.")
            room["ttl_hours"] = ttl
            log(room, me["name"], "set-room-lifetime",
                "never expires" if ttl == 0 else f"{ttl}h of inactivity")
        if "room_name" in data:
            room["name"] = (data["room_name"] or "").strip()[:80] or room["name"]
            log(room, me["name"], "rename-room", room["name"])
        return jsonify(public_state(room, me))


@app.post("/api/r/<room_id>/leave")
def api_leave(room_id):
    """Tab closed: mark offline but KEEP the vote so the statistics stay right."""
    with LOCK:
        room = ROOMS.get(room_id)
        if room:
            u = room["users"].get(get_token() or "")
            if u:
                u["online"] = False
                log(room, u["name"], "left", "vote kept in the statistics")
        return jsonify({"ok": True})


# --------------------------------------------------------------------------- #
# API — the room's own archive (ADMIN ONLY, no global history endpoint)
# --------------------------------------------------------------------------- #

@app.get("/api/r/<room_id>/history")
def api_room_history(room_id):
    with LOCK:
        room = get_room(room_id, touch=False)
        require_admin(room)                         # 403 for everybody else
        path = os.path.join(HISTORY_DIR, room["history_file"])
        if not os.path.exists(path):
            return jsonify({"name": room["history_file"], "exists": False,
                            "content": ""})
        with open(path, encoding="utf-8") as f:
            return jsonify({"name": room["history_file"], "exists": True,
                            "content": f.read()})


if __name__ == "__main__":
    os.makedirs(HISTORY_DIR, exist_ok=True)
    # debug=False: the auto-reloader would otherwise wipe all in-memory rooms.
    app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)