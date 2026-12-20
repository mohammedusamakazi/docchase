"""Simulator: a stand-in for the WhatsApp Cloud API and for TallyPrime's XML interface.

The app talks to it exactly as it would to Meta and Tally (only base URLs change), so the code path
under test is the production one. A phone page at http://localhost:8090/ lets you play the client
in a live demo: read the agent's messages, reply in any language, attach a bill.

State is in memory: restart the simulator for a clean run.
"""

from __future__ import annotations

import hashlib
import hmac
import itertools
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import yaml
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response

from simulator.tally import TallyBook

APP_WEBHOOK = os.environ.get("SIM_APP_WEBHOOK", "http://app:8000/webhooks/whatsapp")
APP_SECRET = os.environ.get("SIM_APP_SECRET", "sim-app-secret")
PUBLIC_URL = os.environ.get("SIM_PUBLIC_URL", "http://simulator:8090")
SCENARIO = os.environ.get("SIM_SCENARIO", "simulator/scenarios/ca-firm.yaml")
TEMPLATES = os.environ.get("SIM_TEMPLATES", "config/presets/_templates.yaml")

app = FastAPI(title="DocChase simulator (WhatsApp Cloud API + TallyPrime)")
_ids = itertools.count(1)


@dataclass
class ChatMessage:
    id: str
    direction: str  # out (business -> phone) | in (phone -> business)
    phone: str
    text: str
    at: float
    media_id: str | None = None
    filename: str | None = None


@dataclass
class State:
    messages: list[ChatMessage] = field(default_factory=list)
    media: dict[str, tuple[bytes, str]] = field(default_factory=dict)
    templates: dict[str, Any] = field(default_factory=dict)
    contacts: list[dict[str, Any]] = field(default_factory=list)
    tally: TallyBook = field(default_factory=TallyBook)


state = State()


def _load() -> None:
    if Path(TEMPLATES).exists():
        raw = yaml.safe_load(Path(TEMPLATES).read_text(encoding="utf-8"))
        state.templates = {spec["whatsapp_name"]: spec for spec in raw.values()}
    if Path(SCENARIO).exists():
        scenario = yaml.safe_load(Path(SCENARIO).read_text(encoding="utf-8"))
        state.contacts = scenario.get("counterparties", [])
        state.tally.load_bills(scenario.get("outstanding", []))


_load()


def _render_template(body: dict[str, Any]) -> str:
    template = body["template"]
    spec = state.templates.get(template["name"])
    params = [
        p.get("text", "") for c in template.get("components", []) for p in c.get("parameters", [])
    ]
    if not spec:
        return f"[template {template['name']}] " + " | ".join(params)
    language = template.get("language", {}).get("code", "en")
    text = spec["text"].get(language) or spec["text"]["en"]
    return text.format(**dict(zip(spec["params"], params, strict=False)))


# ------------------------------------------------------------------ WhatsApp Cloud API (fake)


@app.post("/{version}/{phone_id}/messages")
async def send_message(version: str, phone_id: str, request: Request) -> dict[str, Any]:
    body = await request.json()
    if body.get("type") == "template":
        text = _render_template(body)
    elif body.get("type") == "text":
        text = body["text"]["body"]
    else:
        raise HTTPException(400, "unsupported message type")
    message_id = f"wamid.SIMOUT{next(_ids)}"
    state.messages.append(
        ChatMessage(message_id, "out", "+" + str(body["to"]).lstrip("+"), text, time.time())
    )
    return {
        "messaging_product": "whatsapp",
        "contacts": [{"wa_id": body["to"]}],
        "messages": [{"id": message_id}],
    }


@app.get("/media/{media_id}")
def media_bytes(media_id: str) -> Response:
    if media_id not in state.media:
        raise HTTPException(404)
    data, mime = state.media[media_id]
    return Response(data, media_type=mime)


# ------------------------------------------------------------------ the phone side


def _webhook_payload(phone: str, message: dict[str, Any]) -> dict[str, Any]:
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "SIM",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "contacts": [{"wa_id": phone.lstrip("+")}],
                            "messages": [
                                {
                                    "from": phone.lstrip("+"),
                                    "timestamp": str(int(time.time())),
                                    **message,
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }


async def deliver(
    phone: str, text: str = "", file: tuple[str, bytes, str] | None = None
) -> dict[str, Any]:
    """Send a message from a phone to the business, as Meta's webhook would."""
    message_id = f"wamid.SIMIN{next(_ids)}"
    media_id = None
    if file:
        filename, data, mime = file
        media_id = f"media{next(_ids)}"
        state.media[media_id] = (data, mime)
        kind = (
            "audio"
            if mime.startswith("audio/")
            else "image"
            if mime.startswith("image/")
            else "document"
        )
        payload_message: dict[str, Any] = {
            "id": message_id,
            "type": kind,
            kind: {"id": media_id, "mime_type": mime, "caption": text, "filename": filename},
        }
    else:
        payload_message = {"id": message_id, "type": "text", "text": {"body": text}}
    state.messages.append(
        ChatMessage(message_id, "in", phone, text, time.time(), media_id, file[0] if file else None)
    )
    body = json.dumps(_webhook_payload(phone, payload_message)).encode()
    signature = "sha256=" + hmac.new(APP_SECRET.encode(), body, hashlib.sha256).hexdigest()
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(
            APP_WEBHOOK,
            content=body,
            headers={"Content-Type": "application/json", "X-Hub-Signature-256": signature},
        )
    return {"id": message_id, "status": response.status_code}


@app.post("/sim/send")
async def sim_send(
    phone: str = Form(...), text: str = Form(""), file: UploadFile | None = File(None)
) -> dict[str, Any]:
    attachment = None
    if file is not None and file.filename:
        attachment = (
            file.filename,
            await file.read(),
            file.content_type or "application/octet-stream",
        )
    return await deliver(phone, text, attachment)


@app.get("/sim/conversations")
def conversations() -> dict[str, Any]:
    return {
        "contacts": state.contacts,
        "messages": [m.__dict__ for m in state.messages],
    }


@app.post("/sim/reset")
def reset() -> dict[str, bool]:
    state.messages.clear()
    state.media.clear()
    state.tally = TallyBook()
    _load()
    return {"ok": True}


# ------------------------------------------------------------------ TallyPrime (fake)


@app.post("/tally/")
async def tally(request: Request) -> Response:
    xml = (await request.body()).decode("utf-8")
    return Response(state.tally.handle(xml), media_type="text/xml")


@app.get("/tally/vouchers")
def tally_vouchers() -> JSONResponse:
    return JSONResponse(state.tally.vouchers)


# ------------------------------------------------------------------ phone page


@app.get("/", response_class=HTMLResponse)
def phone_page() -> str:
    return (Path(__file__).parent / "phone.html").read_text(encoding="utf-8")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


# Registered last: this pattern would otherwise shadow /sim/..., /media/... and /tally/... routes.
@app.get("/{version}/{media_id}")
def media_info(version: str, media_id: str) -> dict[str, str]:
    if media_id not in state.media:
        raise HTTPException(404)
    return {
        "url": f"{PUBLIC_URL}/media/{media_id}",
        "mime_type": state.media[media_id][1],
        "id": media_id,
    }
