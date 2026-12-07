"""WhatsApp Business Cloud API: send messages, verify and parse webhooks, download media.

The simulator in /simulator implements the same endpoints, so CI and demos run this exact code with
only `DOCCHASE_WHATSAPP_BASE_URL` changed.
"""

from __future__ import annotations

import hashlib
import hmac
from datetime import UTC, datetime
from typing import Any

import httpx

from app.channels.base import Attachment, ChannelError, InboundMessage
from app.config import Settings

LANGUAGE_CODES = {"en": "en", "hi": "hi", "hinglish": "en"}
_EXTENSIONS = {
    "application/pdf": "pdf",
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "audio/ogg": "ogg",
}


def verify_signature(app_secret: str, body: bytes, header: str | None) -> bool:
    if not app_secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256="))


class WhatsAppChannel:
    name = "whatsapp"

    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self._phone_id = settings.whatsapp_phone_number_id
        self._version = settings.whatsapp_api_version
        self._client = client or httpx.Client(
            base_url=settings.whatsapp_base_url,
            headers={"Authorization": f"Bearer {settings.whatsapp_token.get_secret_value()}"},
            timeout=30,
        )

    def _post(self, body: dict[str, Any]) -> str:
        try:
            response = self._client.post(f"/{self._version}/{self._phone_id}/messages", json=body)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ChannelError(f"WhatsApp send failed: {exc}") from exc
        return str(response.json()["messages"][0]["id"])

    def send_template(
        self, to: str, template_name: str, language: str, params: list[str], rendered_text: str
    ) -> str:
        return self._post(
            {
                "messaging_product": "whatsapp",
                "to": to.lstrip("+"),
                "type": "template",
                "template": {
                    "name": template_name,
                    "language": {"code": LANGUAGE_CODES.get(language, "en")},
                    "components": [
                        {
                            "type": "body",
                            "parameters": [{"type": "text", "text": p} for p in params],
                        }
                    ],
                },
            }
        )

    def send_text(self, to: str, text: str) -> str:
        return self._post(
            {
                "messaging_product": "whatsapp",
                "to": to.lstrip("+"),
                "type": "text",
                "text": {"body": text, "preview_url": False},
            }
        )

    def download_media(self, media_id: str) -> tuple[bytes, str]:
        try:
            meta = self._client.get(f"/{self._version}/{media_id}")
            meta.raise_for_status()
            info = meta.json()
            content = self._client.get(info["url"])
            content.raise_for_status()
        except (httpx.HTTPError, KeyError) as exc:
            raise ChannelError(f"WhatsApp media download failed: {exc}") from exc
        return content.content, str(info.get("mime_type", "application/octet-stream"))

    def parse_webhook(self, payload: dict[str, Any]) -> list[InboundMessage]:
        """Inbound messages from a webhook body; media is downloaded here."""
        messages: list[InboundMessage] = []
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                for raw in change.get("value", {}).get("messages", []):
                    messages.append(self._to_message(raw))
        return messages

    def _to_message(self, raw: dict[str, Any]) -> InboundMessage:
        kind = raw.get("type", "text")
        sender = "+" + str(raw["from"]).lstrip("+")
        received = datetime.fromtimestamp(int(raw.get("timestamp", "0")), tz=UTC)
        message = InboundMessage(
            channel=self.name,
            external_id=str(raw["id"]),
            sender=sender,
            text="",
            received_at=received,
        )
        if kind == "text":
            message.text = raw.get("text", {}).get("body", "")
        elif kind in {"image", "document", "audio"}:
            media = raw[kind]
            data, mime = self.download_media(str(media["id"]))
            message.text = media.get("caption", "")
            filename = media.get("filename") or f"{raw['id']}.{_EXTENSIONS.get(mime, 'bin')}"
            attachment = Attachment(filename=filename, media_type=mime.split(";")[0], data=data)
            if kind == "audio":
                message.audio = attachment
            else:
                message.attachments.append(attachment)
        else:
            message.text = f"[unsupported WhatsApp message type: {kind}]"
        return message
