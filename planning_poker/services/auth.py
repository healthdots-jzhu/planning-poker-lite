from __future__ import annotations

import re
import secrets
import threading
from datetime import datetime, timedelta
from typing import Dict, Optional

from ..config import Config
from ..errors import AuthRequiredError, RateLimitedError, ValidationError
from ..repositories.base import IdentityRepository, OtpRepository, SessionRepository
from .mailer import Mailer

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s.]+\.[^@\s]{2,}$")


def normalize_email(raw: str) -> str:
    email = (raw or "").strip().lower()
    if not EMAIL_RE.match(email) or len(email) > 160:
        raise ValidationError("Please enter a valid e-mail address.")
    return email


class AuthService:
    """E-mail + one-time-code authentication.

    The e-mail address IS the identity: the same address is the same person in
    every room, whatever display name is used there.
    """

    def __init__(self, config: Config, otps: OtpRepository,
                 sessions: SessionRepository, identities: IdentityRepository,
                 mailer: Mailer):
        self._config = config
        self._otps = otps
        self._sessions = sessions
        self._identities = identities
        self._mailer = mailer
        self._lock = threading.RLock()

    # -- step 1: request a code -------------------------------------------
    def request_code(self, raw_email: str, context: str = "") -> Dict:
        email = normalize_email(raw_email)
        now = datetime.now()
        with self._lock:
            existing = self._otps.get(email)
            if existing and (now - existing["created_at"]).total_seconds() \
                    < self._config.otp_resend_interval_sec:
                raise RateLimitedError("A code was just sent — please wait a few "
                                       "seconds before requesting another one.")
            code = "".join(secrets.choice("0123456789")
                           for _ in range(self._config.otp_length))
            self._otps.put(email, {
                "code": code,
                "created_at": now,
                "expires_at": now + timedelta(seconds=self._config.otp_ttl_sec),
                "attempts": 0,
            })

        minutes = max(1, self._config.otp_ttl_sec // 60)
        self._mailer.send(
            to=email,
            subject=f"Your Planning Poker sign-in code: {code}",
            body=(f"Your one-time code is {code}.\n"
                  f"It expires in {minutes} minute(s).\n"
                  + (f"\nContext: {context}\n" if context else "")
                  + "\nIf you did not request this code, ignore this e-mail.\n"),
        )
        response = {"email": email, "expires_in": self._config.otp_ttl_sec,
                    "delivery": self._config.mailer}
        if self._config.expose_otp_in_response and self._config.is_dev:
            # local/dev convenience: the UI auto-fills this
            response["dev_code"] = code
            response["dev_hint"] = ("Mock mail transport: the code was written to "
                                    "var/outbox and auto-filled for you.")
        return response

    # -- step 2: verify ----------------------------------------------------
    def verify_code(self, raw_email: str, raw_code: str) -> Dict:
        email = normalize_email(raw_email)
        code = (raw_code or "").strip()
        now = datetime.now()
        with self._lock:
            record = self._otps.get(email)
            if not record:
                raise ValidationError("No code was requested for this address.")
            if now > record["expires_at"]:
                self._otps.delete(email)
                raise ValidationError("That code has expired — request a new one.")
            if record["attempts"] >= self._config.otp_max_attempts:
                self._otps.delete(email)
                raise ValidationError("Too many wrong attempts — request a new code.")
            if not secrets.compare_digest(code, record["code"]):
                record["attempts"] += 1
                self._otps.put(email, record)
                remaining = self._config.otp_max_attempts - record["attempts"]
                raise ValidationError(f"Incorrect code. {remaining} attempt(s) left.")

            self._otps.delete(email)
            token = secrets.token_urlsafe(32)
            self._sessions.create(token, {
                "email": email,
                "created_at": now,
                "expires_at": now + timedelta(hours=self._config.session_ttl_hours),
            })
        identity = self._identities.upsert(email)
        return {"session_token": token, "identity": self.public_identity(identity)}

    # -- sessions ----------------------------------------------------------
    def identity_for_token(self, token: Optional[str]) -> Dict:
        if not token:
            raise AuthRequiredError("Sign in with your e-mail address to continue.")
        record = self._sessions.get(token)
        if not record:
            raise AuthRequiredError("Your session is unknown — please sign in again.")
        if datetime.now() > record["expires_at"]:
            self._sessions.delete(token)
            raise AuthRequiredError("Your session expired — please sign in again.")
        return self._identities.upsert(record["email"])

    def logout(self, token: Optional[str]) -> None:
        if token:
            self._sessions.delete(token)

    # -- identities --------------------------------------------------------
    def remember_display_name(self, email: str, display_name: str) -> None:
        self._identities.upsert(email, display_name)

    def record_admin_room(self, email: str, room_id: str) -> None:
        self._identities.record_admin_room(email, room_id)

    @staticmethod
    def public_identity(identity: Dict) -> Dict:
        return {
            "email": identity["email"],
            "last_display_name": identity.get("last_display_name", ""),
            "admin_rooms": list(identity.get("admin_rooms", [])),
        }
