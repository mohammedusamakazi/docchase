"""Runtime settings (environment variables) and the business preset (YAML).

Settings say *where* things run (database, model provider, channels). The preset says *how this
business works* (checklists, reminder cadence, templates, limits, autonomy). Onboarding a new
business is a preset plus environment variables, never a code change.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ModelProviderName = Literal["ollama", "anthropic", "bedrock", "vertex"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DOCCHASE_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://docchase:docchase@localhost:5432/docchase"
    preset: str = "ca-firm"
    presets_dir: Path = Path("config/presets")
    data_dir: Path = Path("data")
    timezone: str = "Asia/Kolkata"
    demo_mode: bool = False  # enables the simulator clock and the phone simulator page

    # Owner bootstrap (first start only) and web sessions
    owner_username: str = "owner"
    owner_password: SecretStr = SecretStr("")
    owner_phone: str = ""  # E.164, receives approval requests on WhatsApp
    session_secret: SecretStr = SecretStr("change-me")

    # AI: local by default; cloud is an explicit opt-in second route
    model_provider: ModelProviderName = "ollama"
    ollama_url: str = "http://ollama:11434"
    text_model: str = "qwen3:8b"
    vision_model: str = "qwen3-vl:8b-instruct"
    cloud_enabled: bool = False
    cloud_provider: Literal["anthropic", "bedrock", "vertex"] = "anthropic"
    cloud_document_model: str = "claude-sonnet-5-5"
    cloud_reply_model: str = "claude-haiku-5-5"
    aws_region: str = "ap-south-1"
    vertex_project: str = ""
    vertex_region: str = "global"
    cloud_daily_budget_usd: float = 2.0
    cloud_monthly_budget_usd: float = 40.0
    cloud_prices: dict[str, tuple[float, float]] = Field(default_factory=dict)  # USD per M tokens
    local_seconds_per_document: float = 180.0
    whisper_model: str = "small"
    ocr_engine: Literal["tesseract", "paddle"] = "tesseract"

    # Channels: the simulator is a stand-in for the WhatsApp Cloud API, so one code path is tested
    whatsapp_base_url: str = "https://graph.facebook.com"
    whatsapp_api_version: str = "v24.0"
    whatsapp_phone_number_id: str = ""
    whatsapp_token: SecretStr = SecretStr("")
    whatsapp_app_secret: SecretStr = SecretStr("")
    whatsapp_verify_token: SecretStr = SecretStr("")
    email_enabled: bool = False
    imap_host: str = ""
    imap_user: str = ""
    imap_password: SecretStr = SecretStr("")
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_starttls: bool = True
    smtp_user: str = ""
    smtp_password: SecretStr = SecretStr("")
    email_from: str = ""

    # System of record
    ledger: Literal["tally", "excel", "none"] = "tally"
    tally_url: str = "http://localhost:9000"
    tally_company: str = "Sharma & Associates"
    excel_path: Path = Path("data/ledger.xlsx")


@lru_cache
def get_settings() -> Settings:
    return Settings()


# ---------------------------------------------------------------- business preset


class ChecklistItemSpec(BaseModel):
    code: str
    label: str
    doc_types: list[str] = Field(default_factory=list)  # document types that satisfy this item
    required: bool = True


class ChecklistSpec(BaseModel):
    counterparty_kind: str  # client, customer, supplier, subcontractor
    due_day: int = 10  # day of the month after the period
    items: list[ChecklistItemSpec]


class CadenceSpec(BaseModel):
    first_reminder_days_before_due: int = 5
    repeat_every_days: int = 3
    max_reminders: int = 4
    max_per_counterparty_per_week: int = 2
    max_outbound_per_day: int = 200
    quiet_hours: tuple[int, int] = (20, 9)  # no outbound from 20:00 to 09:00 local time


class LedgerSpec(BaseModel):
    purchase_ledger: str = "Purchase Accounts"
    cgst_ledger: str = "Input CGST"
    sgst_ledger: str = "Input SGST"
    igst_ledger: str = "Input IGST"
    draft_vouchers_for: list[str] = Field(default_factory=lambda: ["purchase_bill"])


class TemplateSpec(BaseModel):
    """An outbound message. WhatsApp needs a pre-approved template name and positional
    parameters; e-mail and the review screens use the text, rendered with the same slots."""

    whatsapp_name: str
    params: list[str] = Field(default_factory=list)  # slot names in WhatsApp parameter order
    text: dict[str, str]  # language -> text with {slot} placeholders

    def render(self, language: str, slots: dict[str, str]) -> str:
        body = self.text.get(language) or self.text["en"]
        return body.format_map(_Slots(slots))


class _Slots(dict[str, str]):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


class Preset(BaseModel):
    name: str
    business_name: str
    languages: list[str] = Field(default_factory=lambda: ["en"])
    tone: Literal["polite", "firm"] = "polite"
    checklists: list[ChecklistSpec] = Field(default_factory=list)
    chase_payments: bool = True
    payment_link_template: str = "upi://pay?pa=business@upi&am={amount}&tn={reference}"
    cadence: CadenceSpec = Field(default_factory=CadenceSpec)
    ledger: LedgerSpec = Field(default_factory=LedgerSpec)
    autonomy: dict[str, int] = Field(default_factory=dict)  # action type -> level 0..2
    money_approval_role: Literal["owner", "staff"] = "owner"
    minutes_saved: dict[str, float] = Field(default_factory=dict)  # per executed action type
    templates: dict[str, TemplateSpec] = Field(default_factory=dict)


def load_preset(name: str | None = None, presets_dir: Path | None = None) -> Preset:
    settings = get_settings()
    directory = presets_dir or settings.presets_dir
    path = directory / f"{name or settings.preset}.yaml"
    with path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    shared = directory / "_templates.yaml"
    if shared.exists():
        with shared.open(encoding="utf-8") as handle:
            data["templates"] = {**yaml.safe_load(handle), **data.get("templates", {})}
    return Preset.model_validate(data)
