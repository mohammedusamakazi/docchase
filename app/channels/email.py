"""E-mail over IMAP (receive) and SMTP (send), using only the standard library."""

from __future__ import annotations

import imaplib
import smtplib
from datetime import UTC, datetime
from email import message_from_bytes, policy
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr, parsedate_to_datetime
from typing import Any

from app.channels.base import Attachment, ChannelError, InboundMessage
from app.config import Settings


def _payload_bytes(part: Any) -> bytes:
    payload = part.get_payload(decode=True)
    return payload if isinstance(payload, bytes) else b""


def parse_email(raw: bytes) -> InboundMessage:
    message = message_from_bytes(raw, policy=policy.default)
    sender = parseaddr(str(message.get("From", "")))[1].lower()
    external_id = str(message.get("Message-ID", "")).strip() or make_msgid()
    try:
        received = parsedate_to_datetime(str(message.get("Date")))
        if received.tzinfo is None:
            received = received.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        received = datetime.now(UTC)
    body = message.get_body(preferencelist=("plain",))
    text = body.get_content() if body is not None else ""
    attachments = [
        Attachment(
            filename=part.get_filename() or "attachment",
            media_type=part.get_content_type(),
            data=_payload_bytes(part),
        )
        for part in message.iter_attachments()
    ]
    subject = str(message.get("Subject", ""))
    return InboundMessage(
        channel="email",
        external_id=external_id,
        sender=sender,
        text=f"{subject}\n{text}".strip(),
        received_at=received,
        attachments=attachments,
    )


class EmailChannel:
    name = "email"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def fetch_unseen(self) -> list[InboundMessage]:
        s = self.settings
        try:
            with imaplib.IMAP4_SSL(s.imap_host) as imap:
                imap.login(s.imap_user, s.imap_password.get_secret_value())
                imap.select("INBOX")
                _, ids = imap.search(None, "UNSEEN")
                messages = []
                for message_id in ids[0].split():
                    _, data = imap.fetch(message_id, "(RFC822)")
                    raw = data[0][1] if data and isinstance(data[0], tuple) else b""
                    messages.append(parse_email(raw))
                return messages
        except (imaplib.IMAP4.error, OSError) as exc:
            raise ChannelError(f"IMAP fetch failed: {exc}") from exc

    def _send(self, to: str, subject: str, text: str) -> str:
        s = self.settings
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = s.email_from, to, subject
        message["Message-ID"] = make_msgid()
        message.set_content(text)
        try:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=30) as smtp:
                if s.smtp_starttls:
                    smtp.starttls()
                if s.smtp_user:
                    smtp.login(s.smtp_user, s.smtp_password.get_secret_value())
                smtp.send_message(message)
        except (smtplib.SMTPException, OSError) as exc:
            raise ChannelError(f"SMTP send failed: {exc}") from exc
        return str(message["Message-ID"])

    def send_template(
        self, to: str, template_name: str, language: str, params: list[str], rendered_text: str
    ) -> str:
        return self._send(to, "Reminder", rendered_text)

    def send_text(self, to: str, text: str) -> str:
        return self._send(to, "Re: your documents", text)
