"""Channel interface shared by WhatsApp and e-mail."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class Attachment:
    filename: str
    media_type: str
    data: bytes


@dataclass
class InboundMessage:
    channel: str  # whatsapp | email
    external_id: str
    sender: str  # E.164 phone or e-mail address
    text: str
    received_at: datetime
    attachments: list[Attachment] = field(default_factory=list)
    audio: Attachment | None = None  # WhatsApp voice note


class ChannelError(RuntimeError):
    pass


class Channel(Protocol):
    name: str

    def send_template(self, to: str, template_name: str, language: str, params: list[str],
                      rendered_text: str) -> str:
        """Send an approved template. Returns the provider's message id."""
        ...

    def send_text(self, to: str, text: str) -> str:
        """Send free text (WhatsApp: only inside the 24-hour customer-service window)."""
        ...
