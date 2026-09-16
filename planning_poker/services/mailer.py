from __future__ import annotations

import logging
import os
import smtplib
from abc import ABC, abstractmethod
from datetime import datetime
from email.message import EmailMessage

from ..config import Config
from ..utils.files import ensure_dir, write_text_atomic

logger = logging.getLogger(__name__)


class Mailer(ABC):
    @abstractmethod
    def send(self, to: str, subject: str, body: str) -> None: ...


class ConsoleMailer(Mailer):
    """Mock transport for local development: logs the mail and drops a copy in
    the outbox directory so it can be inspected like a real inbox."""

    def __init__(self, config: Config):
        self._config = config

    def send(self, to: str, subject: str, body: str) -> None:
        logger.warning("[MOCK MAIL] to=%s subject=%s\n%s", to, subject, body)
        ensure_dir(self._config.outbox_dir)
        safe = "".join(ch if ch.isalnum() or ch in "._-@" else "_" for ch in to)
        name = f"{datetime.now().strftime('%Y%m%dT%H%M%S%f')}-{safe}.txt"
        write_text_atomic(os.path.join(self._config.outbox_dir, name),
                          f"To: {to}\nSubject: {subject}\n\n{body}\n")


class SmtpMailer(Mailer):
    def __init__(self, config: Config):
        self._config = config

    def send(self, to: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["From"] = self._config.mail_from
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)
        with smtplib.SMTP(self._config.smtp_host, self._config.smtp_port, timeout=10) as smtp:
            smtp.send_message(message)


def build_mailer(config: Config) -> Mailer:
    return SmtpMailer(config) if config.mailer == "smtp" else ConsoleMailer(config)
