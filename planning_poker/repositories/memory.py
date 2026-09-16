from __future__ import annotations

import threading
from datetime import datetime
from typing import Dict, List, Optional

from ..domain.models import Room
from .base import IdentityRepository, OtpRepository, RoomRepository, SessionRepository


class InMemoryRoomRepository(RoomRepository):
    def __init__(self):
        self._rooms: Dict[str, Room] = {}
        self._lock = threading.RLock()

    def add(self, room: Room) -> None:
        with self._lock:
            self._rooms[room.id] = room

    def get(self, room_id: str) -> Optional[Room]:
        with self._lock:
            return self._rooms.get(room_id)

    def delete(self, room_id: str) -> None:
        with self._lock:
            self._rooms.pop(room_id, None)

    def all(self) -> List[Room]:
        with self._lock:
            return list(self._rooms.values())

    def exists(self, room_id: str) -> bool:
        with self._lock:
            return room_id in self._rooms


class InMemoryOtpRepository(OtpRepository):
    def __init__(self):
        self._data: Dict[str, Dict] = {}
        self._lock = threading.RLock()

    def put(self, email, record): 
        with self._lock:
            self._data[email] = record

    def get(self, email):
        with self._lock:
            return self._data.get(email)

    def delete(self, email):
        with self._lock:
            self._data.pop(email, None)


class InMemorySessionRepository(SessionRepository):
    def __init__(self):
        self._data: Dict[str, Dict] = {}
        self._lock = threading.RLock()

    def create(self, token, record):
        with self._lock:
            self._data[token] = record

    def get(self, token):
        with self._lock:
            return self._data.get(token)

    def delete(self, token):
        with self._lock:
            self._data.pop(token, None)


class InMemoryIdentityRepository(IdentityRepository):
    def __init__(self):
        self._data: Dict[str, Dict] = {}
        self._lock = threading.RLock()

    def upsert(self, email: str, display_name: Optional[str] = None) -> Dict:
        with self._lock:
            identity = self._data.setdefault(email, {
                "email": email,
                "first_seen": datetime.now(),
                "last_display_name": display_name or "",
                "admin_rooms": [],
            })
            if display_name:
                identity["last_display_name"] = display_name
            return identity

    def get(self, email: str) -> Optional[Dict]:
        with self._lock:
            return self._data.get(email)

    def record_admin_room(self, email: str, room_id: str) -> None:
        with self._lock:
            identity = self.upsert(email)
            if room_id not in identity["admin_rooms"]:
                identity["admin_rooms"].append(room_id)
