from __future__ import annotations

import os
import threading
from datetime import datetime
from typing import Dict, List, Optional

from ..config import Config
from ..domain.models import Room
from ..domain.stats import build_results
from ..errors import ForbiddenError, NotFoundError, StorageError
from ..utils.files import (ensure_dir, read_json, read_text, write_json_atomic,
                           write_text_atomic)

SCHEMA_VERSION = 2
INDEX_FILE = "index.json"


def _iso(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%S")


class ArchiveService:
    """Structured, per-room history.

    * `history/<room-id>.json` is the single source of truth (one file per room,
      schema-versioned, appended round by round, idempotent per round number).
    * `history/<room-id>.md` is re-rendered from the JSON on every save, so it
      can never duplicate a round or interleave two rooms.
    * `history/index.json` maps rooms to the e-mails allowed to read them.
    """

    def __init__(self, config: Config):
        self._config = config
        self._lock = threading.RLock()
        ensure_dir(config.history_dir)

    # -- paths -------------------------------------------------------------
    def _json_path(self, room_id: str) -> str:
        return os.path.join(self._config.history_dir, f"{room_id}.json")

    def _md_path(self, room_id: str) -> str:
        return os.path.join(self._config.history_dir, f"{room_id}.md")

    def _index_path(self) -> str:
        return os.path.join(self._config.history_dir, INDEX_FILE)

    # -- write -------------------------------------------------------------
    def save_round(self, room: Room, final_estimate: str,
                   closed_at: datetime) -> Dict:
        """Persist one closed round. Raises StorageError on failure so the
        caller can keep the round OPEN. Safe to retry (idempotent)."""
        with self._lock:
            try:
                document = read_json(self._json_path(room.id)) or self._new_document(room)
                document["room"]["name"] = room.name
                document["admin_emails"] = sorted(set(document.get("admin_emails", []))
                                                  | set(room.admin_emails))
                document["updated_at"] = _iso(datetime.now())

                already = any(r["round"] == room.round_number
                              for r in document["rounds"])
                if not already:
                    document["rounds"].append(
                        self._round_document(room, final_estimate, closed_at))
                    document["rounds"].sort(key=lambda r: r["round"])

                write_json_atomic(self._json_path(room.id), document)
                write_text_atomic(self._md_path(room.id), self.render_markdown(document))
                self._update_index(document)
            except OSError as exc:
                raise StorageError(
                    f"Could not write the archive ({exc.strerror or exc}). "
                    f"The round is still OPEN — fix the problem and try again."
                ) from exc

            return {"room_id": room.id,
                    "json_file": os.path.basename(self._json_path(room.id)),
                    "markdown_file": os.path.basename(self._md_path(room.id)),
                    "rounds": len(document["rounds"]),
                    "already_archived": already}

    def _new_document(self, room: Room) -> Dict:
        return {
            "schema_version": SCHEMA_VERSION,
            "room": {
                "id": room.id,
                "name": room.name,
                "created_at": _iso(room.created_at),
                "creator_email": room.creator_email,
            },
            "admin_emails": list(room.admin_emails),
            "created_at": _iso(datetime.now()),
            "updated_at": _iso(datetime.now()),
            "rounds": [],
        }

    @staticmethod
    def _round_document(room: Room, final_estimate: str, closed_at: datetime) -> Dict:
        results = build_results(room)
        duration = round((closed_at - room.round_started_at).total_seconds() / 60, 1)
        return {
            "round": room.round_number,
            "task": {"title": room.task_title, "description": room.task_description},
            "opened_at": _iso(room.round_started_at),
            "closed_at": _iso(closed_at),
            "duration_minutes": duration,
            "final_estimate": final_estimate,
            "statistics": {
                "participants": results["participants"],
                "votes_cast": results["votes_cast"],
                "distribution": results["distribution"],
                "min": results["min"],
                "median": results["median"],
                "average": results["average"],
                "max": results["max"],
                "unanimous": results["unanimous"],
                "unsure_votes": results["unsure_votes"],
            },
            "participants": [{
                "name": p.display_name,
                "email": p.email,
                "is_admin": p.is_admin,
                "vote": p.vote,
                "changes": p.change_count,
                "hesitations": [{"between": [h.low, h.high],
                                 "rethink_seconds": h.gap_seconds,
                                 "at": _iso(h.at)} for h in p.hesitations],
                "present_at_close": p.online,
                "note": p.note.strip(),
            } for p in sorted(room.participants.values(), key=lambda p: p.display_name)],
            "hesitation_report": results["hesitations"],
            "activity": [{"at": _iso(a.at), "actor": a.actor,
                          "action": a.action, "detail": a.detail}
                         for a in room.activity],
        }

    def _update_index(self, document: Dict) -> None:
        index = read_json(self._index_path()) or {"schema_version": SCHEMA_VERSION,
                                                  "rooms": {}}
        room_id = document["room"]["id"]
        index["rooms"][room_id] = {
            "room_id": room_id,
            "name": document["room"]["name"],
            "created_at": document["room"]["created_at"],
            "updated_at": document["updated_at"],
            "rounds": len(document["rounds"]),
            "admin_emails": document["admin_emails"],
        }
        write_json_atomic(self._index_path(), index)

    # -- read --------------------------------------------------------------
    def list_for_admin(self, email: str) -> List[Dict]:
        index = read_json(self._index_path()) or {"rooms": {}}
        entries = [dict(entry) for entry in index["rooms"].values()
                   if email in entry.get("admin_emails", [])]
        for entry in entries:
            entry.pop("admin_emails", None)
        entries.sort(key=lambda e: e["updated_at"], reverse=True)
        return entries

    def get_for_admin(self, room_id: str, email: str) -> Dict:
        document: Optional[Dict] = read_json(self._json_path(room_id))
        if not document:
            raise NotFoundError("No archive exists for this room yet.")
        if email not in document.get("admin_emails", []):
            raise ForbiddenError("Only an admin of that room can read its archive.")
        return {
            "room": document["room"],
            "rounds": document["rounds"],
            "json_file": f"{room_id}.json",
            "markdown_file": f"{room_id}.md",
            "markdown": read_text(self._md_path(room_id)) or self.render_markdown(document),
        }

    # -- rendering ---------------------------------------------------------
    @staticmethod
    def _cell(value) -> str:
        text = "" if value is None else str(value)
        return " ".join(text.replace("|", "\\|").split()) or "—"

    @classmethod
    def render_markdown(cls, document: Dict) -> str:
        room = document["room"]
        lines = [f"# Story Point Estimation — {cls._cell(room['name'])}", "",
                 f"- **Room key:** `{room['id']}`",
                 f"- **Created:** {room['created_at']}",
                 f"- **Created by:** {cls._cell(room['creator_email'])}",
                 f"- **Admins:** {cls._cell(', '.join(document.get('admin_emails', [])))}",
                 f"- **Rounds archived:** {len(document['rounds'])}",
                 f"- **Last update:** {document.get('updated_at', '')}",
                 "", "> Generated from "
                 f"`{room['id']}.json` (schema v{document.get('schema_version')}) — "
                 "the JSON file is the source of truth.", "", "---", ""]

        for entry in document["rounds"]:
            stats = entry["statistics"]
            lines += [
                f"## Round {entry['round']} — "
                f"{entry['task']['title'] or 'Untitled task'}", "",
                f"- **Opened:** {entry['opened_at']}",
                f"- **Closed:** {entry['closed_at']} "
                f"(duration {entry['duration_minutes']} min)",
                "- **Participants ({}):** {}".format(
                    stats["participants"],
                    cls._cell(", ".join(
                        p["name"]
                        + (" *(admin)*" if p["is_admin"] else "")
                        + ("" if p["present_at_close"] else " *(left)*")
                        for p in entry["participants"]))),
                "",
                "### Task description", "",
                entry["task"]["description"].strip() or "_No description provided._",
                "",
                "### Result", "",
                f"- **Final agreed estimate (recorded by the admin):** "
                f"`{entry['final_estimate']}`",
                f"- **Unanimous:** `{stats['unanimous'] or 'no'}`",
                "- **Supporting statistics — min / median / average / max:** "
                "{} / {} / {} / {}".format(stats["min"] or "-",
                                           stats["median"] if stats["median"] is not None else "-",
                                           stats["average"] if stats["average"] is not None else "-",
                                           stats["max"] or "-"),
                f"- **Votes cast:** {stats['votes_cast']} of {stats['participants']}"
                + (f" (unsure '?' = {stats['unsure_votes']})" if stats["unsure_votes"] else ""),
                "", "#### Vote distribution", "", "| Points | Votes |", "| --- | --- |",
            ]
            for item in stats["distribution"]:
                lines.append(f"| {item['value']} | {'*' * item['count']} {item['count']} |")
            lines += ["", "#### Individual votes & justification", "",
                      "| Participant | E-mail | Vote | Changes | Hesitations | "
                      "Present at close | Note |",
                      "| --- | --- | --- | --- | --- | --- | --- |"]
            for p in entry["participants"]:
                lines.append("| {} | {} | {} | {} | {} | {} | {} |".format(
                    cls._cell(p["name"]), cls._cell(p["email"]), p["vote"] or "—",
                    p["changes"], len(p["hesitations"]),
                    "yes" if p["present_at_close"] else "no", cls._cell(p["note"])))
            lines += ["", "#### Hesitation analysis", ""]
            if entry["hesitation_report"]:
                lines += ["| Between | People | Occurrences | Avg re-think | "
                          "Max re-think | Who |",
                          "| --- | --- | --- | --- | --- | --- |"]
                for h in entry["hesitation_report"]:
                    lines.append("| {} | {} | {} | {}s | {}s | {} |".format(
                        h["pair"], h["people_count"], h["events"],
                        h["avg_rethink_sec"], h["max_rethink_sec"],
                        cls._cell(", ".join(h["people"]))))
            else:
                lines.append("_No hesitation detected._")
            lines += ["", "#### Activity audit trail", "",
                      "| Time | User | Action | Detail |", "| --- | --- | --- | --- |"]
            for a in entry["activity"]:
                lines.append("| {} | {} | {} | {} |".format(
                    a["at"][11:], cls._cell(a["actor"]),
                    cls._cell(a["action"]), cls._cell(a["detail"])))
            lines += ["", "---", ""]
        return "\n".join(lines)
