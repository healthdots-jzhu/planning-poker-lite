from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from .cards import Deck


def _now() -> datetime:
    return datetime.now()


@dataclass
class Click:
    value: str
    at: datetime


@dataclass
class Hesitation:
    low: str
    high: str
    gap_seconds: float
    at: datetime

    @property
    def pair(self) -> str:
        return f"{self.low} / {self.high}"


@dataclass
class ActivityEntry:
    at: datetime
    actor: str
    action: str
    detail: str = ""


@dataclass
class Participant:
    """A person inside a room. Identity is the e-mail; the name is cosmetic."""

    email: str
    display_name: str
    is_admin: bool = False
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    joined_at: datetime = field(default_factory=_now)
    last_seen: datetime = field(default_factory=_now)
    online: bool = True
    vote: Optional[str] = None
    vote_at: Optional[datetime] = None
    note: str = ""
    clicks: List[Click] = field(default_factory=list)
    hesitations: List[Hesitation] = field(default_factory=list)
    change_count: int = 0

    # -- presence ---------------------------------------------------------
    def touch(self) -> None:
        self.last_seen = _now()
        self.online = True

    def is_stale(self, offline_after_sec: int) -> bool:
        return self.online and (_now() - self.last_seen).total_seconds() > offline_after_sec

    # -- voting -----------------------------------------------------------
    def register_click(self, value: str, hesitation_threshold_sec: float) -> Optional[Hesitation]:
        """Record a card click and detect a hesitation.

        A hesitation = switching to an ADJACENT card at least
        `hesitation_threshold_sec` after the previous click.
        """
        at = _now()
        hesitation: Optional[Hesitation] = None
        if self.clicks:
            previous = self.clicks[-1]
            gap = (at - previous.at).total_seconds()
            if previous.value != value:
                self.change_count += 1
                if Deck.are_adjacent(previous.value, value) and gap >= hesitation_threshold_sec:
                    low, high = Deck.ordered_pair(previous.value, value)
                    hesitation = Hesitation(low=low, high=high,
                                            gap_seconds=round(gap, 1), at=at)
                    self.hesitations.append(hesitation)
        self.clicks.append(Click(value=value, at=at))
        self.vote = value
        self.vote_at = at
        return hesitation

    def reset_round(self) -> None:
        self.vote = None
        self.vote_at = None
        self.note = ""
        self.clicks = []
        self.hesitations = []
        self.change_count = 0


@dataclass
class Room:
    id: str
    name: str
    creator_email: str
    ttl_hours: int
    created_at: datetime = field(default_factory=_now)
    touched_at: datetime = field(default_factory=_now)
    round_number: int = 1
    round_started_at: datetime = field(default_factory=_now)
    task_title: str = ""
    task_description: str = ""
    revealed: bool = False
    closed: bool = False
    final_estimate: str = ""
    rounds_saved: int = 0
    participants: Dict[str, Participant] = field(default_factory=dict)   # email -> p
    activity: List[ActivityEntry] = field(default_factory=list)
    admin_emails: List[str] = field(default_factory=list)                # ever been admin

    # -- lifecycle --------------------------------------------------------
    def touch(self) -> None:
        self.touched_at = _now()

    def is_expired(self) -> bool:
        if not self.ttl_hours:          # 0 == never expires
            return False
        return _now() - self.touched_at > timedelta(hours=self.ttl_hours)

    # -- participants -----------------------------------------------------
    def participant(self, email: str) -> Optional[Participant]:
        return self.participants.get(email)

    def participant_by_id(self, participant_id: str) -> Optional[Participant]:
        return next((p for p in self.participants.values() if p.id == participant_id), None)

    def admin(self) -> Optional[Participant]:
        return next((p for p in self.participants.values() if p.is_admin), None)

    def ordered_participants(self) -> List[Participant]:
        return sorted(self.participants.values(), key=lambda p: p.joined_at)

    def grant_admin(self, participant: Participant) -> None:
        for other in self.participants.values():
            other.is_admin = False
        participant.is_admin = True
        if participant.email not in self.admin_emails:
            self.admin_emails.append(participant.email)

    def refresh_presence(self, offline_after_sec: int) -> None:
        """Mark stale people offline; never delete them (their vote must live on)
        and never re-assign the admin role automatically."""
        for participant in self.participants.values():
            if participant.is_stale(offline_after_sec):
                participant.online = False
                self.log(participant.display_name, "disconnected",
                         "vote kept in the statistics")

    # -- rounds -----------------------------------------------------------
    def start_new_round(self) -> None:
        self.round_number += 1
        self.round_started_at = _now()
        self.task_title = ""
        self.task_description = ""
        self.final_estimate = ""
        self.revealed = False
        self.closed = False
        self.activity = []
        for participant in list(self.participants.values()):
            participant.reset_round()

    def drop_offline_except(self, email: str) -> None:
        for key in [e for e, p in self.participants.items() if not p.online and e != email]:
            self.participants.pop(key, None)

    # -- audit ------------------------------------------------------------
    def log(self, actor: str, action: str, detail: str = "") -> None:
        self.activity.append(ActivityEntry(at=_now(), actor=actor,
                                           action=action, detail=str(detail)))
