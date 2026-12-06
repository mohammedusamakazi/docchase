"""Wires settings, preset, providers, channels and connectors for one unit of work.

Everything is created from configuration, and tests pass fakes for any part.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy.orm import Session

from app import runtime
from app.ai.router import ModelRouter
from app.channels.base import Channel
from app.channels.email import EmailChannel
from app.channels.whatsapp import WhatsAppChannel
from app.config import Preset, Settings, get_settings, load_preset
from app.connectors.base import LedgerConnector
from app.connectors.excel import ExcelConnector
from app.connectors.tally import TallyConnector
from app.documents.pipeline import DocumentPipeline


@dataclass
class Services:
    session: Session
    settings: Settings
    preset: Preset
    now: datetime
    router: ModelRouter
    channels: dict[str, Channel] = field(default_factory=dict)
    ledger: LedgerConnector | None = None

    @property
    def pipeline(self) -> DocumentPipeline:
        return DocumentPipeline(self.router)

    def channel(self, name: str) -> Channel:
        if name not in self.channels:
            if name == "whatsapp":
                self.channels[name] = WhatsAppChannel(self.settings)
            elif name == "email":
                self.channels[name] = EmailChannel(self.settings)
            else:
                raise KeyError(name)
        return self.channels[name]


def build_ledger(settings: Settings) -> LedgerConnector | None:
    if settings.ledger == "tally":
        return TallyConnector(settings.tally_url, settings.tally_company)
    if settings.ledger == "excel":
        return ExcelConnector(settings.excel_path)
    return None


def build_services(session: Session, *, settings: Settings | None = None,
                   preset: Preset | None = None, router: ModelRouter | None = None,
                   channels: dict[str, Channel] | None = None,
                   ledger: LedgerConnector | None = None,
                   now: datetime | None = None) -> Services:
    settings = settings or get_settings()
    moment = now or runtime.now(session)
    return Services(
        session=session,
        settings=settings,
        preset=preset or load_preset(settings.preset),
        now=moment,
        router=router or ModelRouter(session, settings, now=moment),
        channels=dict(channels or {}),
        ledger=ledger if ledger is not None else build_ledger(settings),
    )
