from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Dict, List, Optional

from ..domain.models import Room


class RoomRepository(ABC):
    @abstractmethod
    def add(self, room: Room) -> None: ...
    @abstractmethod
    def get(self, room_id: str) -> Optional[Room]: ...
    @abstractmethod
    def delete(self, room_id: str) -> None: ...
    @abstractmethod
    def all(self) -> List[Room]: ...
    @abstractmethod
    def exists(self, room_id: str) -> bool: ...


class OtpRepository(ABC):
    @abstractmethod
    def put(self, email: str, record: Dict) -> None: ...
    @abstractmethod
    def get(self, email: str) -> Optional[Dict]: ...
    @abstractmethod
    def delete(self, email: str) -> None: ...


class SessionRepository(ABC):
    @abstractmethod
    def create(self, token: str, record: Dict) -> None: ...
    @abstractmethod
    def get(self, token: str) -> Optional[Dict]: ...
    @abstractmethod
    def delete(self, token: str) -> None: ...


class IdentityRepository(ABC):
    """One identity per e-mail address, across all rooms."""
    @abstractmethod
    def upsert(self, email: str, display_name: Optional[str] = None) -> Dict: ...
    @abstractmethod
    def get(self, email: str) -> Optional[Dict]: ...
    @abstractmethod
    def record_admin_room(self, email: str, room_id: str) -> None: ...
