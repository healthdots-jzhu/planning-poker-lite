from __future__ import annotations

import random
import string
import threading
from datetime import datetime
from typing import Dict, Optional

from ..config import Config
from ..domain.cards import Deck
from ..domain.models import Participant, Room
from ..errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from ..repositories.base import RoomRepository
from .archive import ArchiveService
from .auth import AuthService


class RoomService:
    """All room use-cases. Pure orchestration: no HTTP, no templates."""

    def __init__(self, config: Config, rooms: RoomRepository,
                 archive: ArchiveService, auth: AuthService):
        self._config = config
        self._rooms = rooms
        self._archive = archive
        self._auth = auth
        self._lock = threading.RLock()

    # -- helpers -----------------------------------------------------------
    def _new_room_id(self) -> str:
        alphabet = string.ascii_lowercase + string.digits
        while True:
            candidate = "-".join("".join(random.choices(alphabet, k=4)) for _ in range(3))
            if not self._rooms.exists(candidate):
                return candidate

    def purge_expired(self) -> None:
        for room in self._rooms.all():
            if room.is_expired():
                self._rooms.delete(room.id)

    def get(self, room_id: str, touch: bool = True) -> Room:
        room = self._rooms.get(room_id)
        if room is None:
            raise NotFoundError(f"Room “{room_id}” does not exist. "
                                f"Check the key, or create a new room.")
        if room.is_expired():
            self._rooms.delete(room_id)
            raise NotFoundError(f"Room “{room_id}” expired after "
                                f"{room.ttl_hours}h of inactivity.")
        if touch:
            room.touch()
        room.refresh_presence(self._config.offline_after_sec)
        return room

    def require_participant(self, room: Room, email: str) -> Participant:
        participant = room.participant(email)
        if participant is None:
            raise ForbiddenError("You have not joined this room yet.")
        participant.touch()
        return participant

    def require_admin(self, room: Room, email: str) -> Participant:
        participant = self.require_participant(room, email)
        if not participant.is_admin:
            raise ForbiddenError("Only the room admin can do that.")
        return participant

    @staticmethod
    def _require_open(room: Room) -> None:
        if room.closed:
            raise ConflictError("This round is closed. The admin must start a new round.")

    # -- use-cases ---------------------------------------------------------
    def create_room(self, name: str, creator_email: str) -> Room:
        with self._lock:
            self.purge_expired()
            room = Room(id=self._new_room_id(),
                        name=(name or "").strip()[:80] or "Estimation session",
                        creator_email=creator_email,
                        ttl_hours=self._config.default_room_ttl_hours)
            room.admin_emails.append(creator_email)
            room.log("system", "room-created", room.id)
            self._rooms.add(room)
        self._auth.record_admin_room(creator_email, room.id)
        return room

    def info(self, room_id: str, email: Optional[str]) -> Dict:
        room = self.get(room_id, touch=False)
        admin = room.admin()
        mine = room.participant(email) if email else None
        return {
            "room_id": room.id,
            "room_name": room.name,
            "is_creator": bool(email and email == room.creator_email),
            "creator_joined": room.creator_email in room.participants,
            "admin_name": admin.display_name if admin else None,
            "participant_count": len(room.participants),
            "my_display_name": mine.display_name if mine else None,
            "joined": mine is not None,
        }

    def join(self, room_id: str, email: str, display_name: str) -> Room:
        name = (display_name or "").strip()[:40]
        if not name:
            raise ValidationError("Please enter the name your team will see.")
        with self._lock:
            room = self.get(room_id)
            participant = room.participant(email)
            if participant is None:
                clash = any(p.display_name.casefold() == name.casefold()
                            for p in room.participants.values())
                if clash:
                    raise ConflictError("That display name is already used in this room.")
                is_creator_first = (email == room.creator_email and room.admin() is None)
                participant = Participant(email=email, display_name=name,
                                          is_admin=is_creator_first)
                room.participants[email] = participant
                if is_creator_first:
                    room.grant_admin(participant)
                room.log(name, "joined",
                         "as admin (room creator)" if is_creator_first else "as voter")
            else:
                if participant.display_name != name:
                    clash = any(p is not participant
                                and p.display_name.casefold() == name.casefold()
                                for p in room.participants.values())
                    if clash:
                        raise ConflictError("That display name is already used in this room.")
                    room.log(participant.display_name, "renamed", name)
                    participant.display_name = name
                else:
                    room.log(name, "reconnected", "")
                participant.touch()
            self._auth.remember_display_name(email, name)
            return room

    def set_task(self, room_id: str, email: str, title: str, description: str) -> Room:
        with self._lock:
            room = self.get(room_id)
            admin = self.require_admin(room, email)
            self._require_open(room)
            room.task_title = (title or "").strip()[:200]
            room.task_description = (description or "").strip()[:8000]
            room.log(admin.display_name, "set-task", room.task_title or "(no title)")
            return room

    def vote(self, room_id: str, email: str, value: str) -> Room:
        with self._lock:
            room = self.get(room_id)
            participant = self.require_participant(room, email)
            self._require_open(room)
            if not Deck.is_valid(value):
                raise ValidationError("Invalid card.")
            hesitation = participant.register_click(
                value, self._config.hesitation_threshold_sec)
            room.log(participant.display_name, "vote", value)
            if hesitation:
                room.log(participant.display_name, "hesitation",
                         f"{hesitation.pair} after {hesitation.gap_seconds}s")
            return room

    def set_note(self, room_id: str, email: str, note: str) -> Room:
        with self._lock:
            room = self.get(room_id)
            participant = self.require_participant(room, email)
            self._require_open(room)
            participant.note = (note or "")[:3000]
            room.log(participant.display_name, "note", participant.note[:80])
            return room

    def set_revealed(self, room_id: str, email: str, revealed: bool) -> Room:
        with self._lock:
            room = self.get(room_id)
            admin = self.require_admin(room, email)
            self._require_open(room)
            room.revealed = bool(revealed)
            room.log(admin.display_name, "reveal" if room.revealed else "hide", "")
            return room

    def close_round(self, room_id: str, email: str, final_estimate: str):
        """Archive first, lock afterwards: a storage failure leaves the round open."""
        with self._lock:
            room = self.get(room_id)
            admin = self.require_admin(room, email)
            if room.closed:
                raise ConflictError("This round is already closed.")
            value = (final_estimate or "").strip()
            if not value:
                raise ValidationError("Record the team's final agreed estimate "
                                      "before closing the round.")
            if not Deck.is_valid(value):
                raise ValidationError("The final estimate must be a card of the deck.")

            closed_at = datetime.now()
            room.log(admin.display_name, "closed-round",
                     f"final agreed estimate = {value}")
            try:
                receipt = self._archive.save_round(room, value, closed_at)
            except Exception:
                room.activity.pop()                 # roll back the audit entry
                raise

            room.final_estimate = value
            room.revealed = True
            room.closed = True
            room.rounds_saved = receipt["rounds"]
            room.log(admin.display_name, "archived", receipt["markdown_file"])
            return room, receipt

    def new_round(self, room_id: str, email: str) -> Room:
        with self._lock:
            room = self.get(room_id)
            admin = self.require_admin(room, email)
            if not room.closed:
                raise ConflictError("Close the current round first.")
            room.drop_offline_except(email)
            room.start_new_round()
            room.log(admin.display_name, "new-round", f"round {room.round_number}")
            return room

    def transfer_admin(self, room_id: str, email: str, participant_id: str) -> Room:
        with self._lock:
            room = self.get(room_id)
            admin = self.require_admin(room, email)
            target = room.participant_by_id(participant_id)
            if target is None:
                raise ValidationError("Participant not found.")
            if target.email == admin.email:
                raise ValidationError("You are already the admin.")
            room.grant_admin(target)
            room.log(admin.display_name, "transfer-admin", f"-> {target.display_name}")
        self._auth.record_admin_room(target.email, room.id)
        return room

    def update_settings(self, room_id: str, email: str, settings: Dict) -> Room:
        with self._lock:
            room = self.get(room_id)
            admin = self.require_admin(room, email)
            if "ttl_hours" in settings:
                try:
                    ttl = int(settings["ttl_hours"])
                except (TypeError, ValueError):
                    raise ValidationError("Invalid room lifetime.")
                if ttl not in self._config.room_ttl_choices:
                    raise ValidationError("Invalid room lifetime.")
                room.ttl_hours = ttl
                room.log(admin.display_name, "set-room-lifetime",
                         "never expires" if ttl == 0 else f"{ttl}h of inactivity")
            if "room_name" in settings:
                name = (settings["room_name"] or "").strip()[:80]
                if name:
                    room.name = name
                    room.log(admin.display_name, "rename-room", name)
            return room

    def leave(self, room_id: str, email: str) -> None:
        """Tab closed: go offline but KEEP the vote so statistics stay correct."""
        with self._lock:
            room = self._rooms.get(room_id)
            if not room:
                return
            participant = room.participant(email)
            if participant:
                participant.online = False
                room.log(participant.display_name, "left",
                         "vote kept in the statistics")
