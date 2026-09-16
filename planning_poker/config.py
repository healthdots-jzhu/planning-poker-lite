from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import List

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    return default if raw is None else raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


@dataclass
class Config:
    """Single place for tunables; every value can be overridden by env var."""

    # --- environment -------------------------------------------------------
    env: str = os.environ.get("PP_ENV", "development")
    secret_key: str = os.environ.get("PP_SECRET_KEY", "dev-secret-change-me")

    # --- estimation rules --------------------------------------------------
    hesitation_threshold_sec: float = float(os.environ.get("PP_HESITATION_SEC", 5.0))
    offline_after_sec: int = _env_int("PP_OFFLINE_AFTER_SEC", 25)

    # --- rooms -------------------------------------------------------------
    default_room_ttl_hours: int = _env_int("PP_ROOM_TTL_HOURS", 24)
    room_ttl_choices: List[int] = field(default_factory=lambda: [1, 4, 8, 24, 72, 168, 0])

    # --- authentication ----------------------------------------------------
    otp_length: int = _env_int("PP_OTP_LENGTH", 6)
    otp_ttl_sec: int = _env_int("PP_OTP_TTL_SEC", 600)
    otp_max_attempts: int = _env_int("PP_OTP_MAX_ATTEMPTS", 5)
    otp_resend_interval_sec: int = _env_int("PP_OTP_RESEND_SEC", 15)
    session_ttl_hours: int = _env_int("PP_SESSION_TTL_HOURS", 12)

    # --- mail --------------------------------------------------------------
    mailer: str = os.environ.get("PP_MAILER", "console")       # console | smtp
    mail_from: str = os.environ.get("PP_MAIL_FROM", "planning-poker@localhost")
    smtp_host: str = os.environ.get("PP_SMTP_HOST", "localhost")
    smtp_port: int = _env_int("PP_SMTP_PORT", 25)
    # dev convenience: expose + auto-fill the OTP in the UI
    expose_otp_in_response: bool = _env_bool("PP_EXPOSE_OTP", True)

    # --- storage -----------------------------------------------------------
    history_dir: str = os.environ.get("PP_HISTORY_DIR", os.path.join(BASE_DIR, "history"))
    outbox_dir: str = os.environ.get("PP_OUTBOX_DIR", os.path.join(BASE_DIR, "var", "outbox"))

    @property
    def is_dev(self) -> bool:
        return self.env != "production"
