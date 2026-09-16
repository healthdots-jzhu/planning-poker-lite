from __future__ import annotations

from typing import Dict, Optional

from ..config import Config
from ..domain.cards import Deck
from ..domain.models import Participant, Room
from ..domain.stats import build_results


def participant_payload(participant: Participant, me: Optional[Participant],
                        reveal: bool) -> Dict:
    return {
        "id": participant.id,
        "name": participant.display_name,
        "is_admin": participant.is_admin,
        "is_me": bool(me and participant.email == me.email),
        "online": participant.online,
        "has_voted": participant.vote is not None,
        "vote": participant.vote if reveal else None,
        "changes": participant.change_count,
        "hesitation_count": len(participant.hesitations),
        "has_note": bool(participant.note.strip()),
    }


def room_state(room: Room, me: Optional[Participant], config: Config,
               room_url: str) -> Dict:
    reveal = room.revealed or room.closed
    is_admin = bool(me and me.is_admin)
    admin = room.admin()
    results = build_results(room)

    return {
        "room_id": room.id,
        "room_name": room.name,
        "room_url": room_url,
        "ttl_hours": room.ttl_hours,
        "ttl_choices": config.room_ttl_choices,
        "rounds_saved": room.rounds_saved,
        "admin_name": admin.display_name if admin else None,
        "admin_online": bool(admin and admin.online),
        "round": room.round_number,
        "task_title": room.task_title,
        "task_description": room.task_description,
        "revealed": room.revealed,
        "closed": room.closed,
        "final_estimate": room.final_estimate,
        "cards": Deck.CARDS,
        "hesitation_threshold": int(config.hesitation_threshold_sec),
        "participants": [participant_payload(p, me, reveal)
                         for p in room.ordered_participants()],
        "me": None if me is None else {
            "id": me.id,
            "email": me.email,
            "name": me.display_name,
            "is_admin": me.is_admin,
            "vote": me.vote,
            "note": me.note,
            "hesitations": [{"pair": h.pair, "gap": h.gap_seconds}
                            for h in me.hesitations],
        },
        "results": results if reveal else None,
        # the audit trail is admin-only
        "activity": ([{"at": a.at.strftime("%H:%M:%S"), "actor": a.actor,
                       "action": a.action, "detail": a.detail}
                      for a in room.activity[-80:]][::-1] if is_admin else None),
    }
