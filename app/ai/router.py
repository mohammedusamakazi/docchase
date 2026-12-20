"""Routes each model call to the right provider, enforces cost limits and records every call.

With `session=None` (offline evals) calls are kept in `router.calls` instead of the database.

Local is the default. The cloud is used only when the owner enabled it, only as a second route for
items the local model left uncertain, and only while today's and this month's spend are under the
caps. Text sent to the cloud is masked first; images are sent as they are (documented in
docs/privacy.md), which is why the cloud route is off by default.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit
from app.ai.providers import (
    BudgetExceeded,
    ClaudeProvider,
    ModelError,
    ModelProvider,
    ModelRequest,
    ModelResult,
    OllamaProvider,
)
from app.config import Settings, get_settings
from app.models import ModelCall
from app.privacy import mask_text


class ModelRouter:
    def __init__(
        self,
        session: Session | None,
        settings: Settings | None = None,
        local: ModelProvider | None = None,
        cloud: ModelProvider | None = None,
        now: datetime | None = None,
    ) -> None:
        self.session = session
        self.settings = settings or get_settings()
        self._local = local
        self._cloud = cloud
        self._now = now or datetime.now(UTC)
        self.calls: list[ModelCall] = []

    # Providers are created lazily, so a test or an offline install never imports what it does
    # not use.
    @property
    def local_provider(self) -> ModelProvider:
        if self._local is None:
            self._local = OllamaProvider(
                self.settings.ollama_url, self.settings.local_seconds_per_document
            )
        return self._local

    @property
    def cloud_available(self) -> bool:
        return self.settings.cloud_enabled or self._cloud is not None

    @property
    def cloud_provider(self) -> ModelProvider:
        if self._cloud is None:
            self._cloud = ClaudeProvider(self.settings)
        return self._cloud

    def local(self, request: ModelRequest, *, vision: bool = False) -> ModelResult:
        model = self.settings.vision_model if vision else self.settings.text_model
        return self._call(self.local_provider, request, model)

    def cloud(self, request: ModelRequest) -> ModelResult:
        if not self.cloud_available:
            raise ModelError("cloud route is disabled")
        self._check_budget()
        masked = ModelRequest(
            purpose=request.purpose,
            system=request.system,
            prompt=mask_text(request.prompt),
            schema=request.schema,
            images=request.images,
            max_tokens=request.max_tokens,
        )
        model = (
            self.settings.cloud_document_model
            if request.purpose == "extract"
            else self.settings.cloud_reply_model
        )
        return self._call(self.cloud_provider, masked, model)

    def spend_usd(self, since: datetime) -> float:
        if self.session is None:  # offline evals: no database, so count this run's own calls
            return sum(c.cost_usd or 0.0 for c in self.calls)
        total = self.session.execute(
            select(func.coalesce(func.sum(ModelCall.cost_usd), 0.0)).where(
                ModelCall.created_at >= since
            )
        ).scalar_one()
        return float(total)

    def _check_budget(self) -> None:
        day_start = self._now.replace(hour=0, minute=0, second=0, microsecond=0)
        month_start = day_start.replace(day=1)
        if self.spend_usd(day_start) >= self.settings.cloud_daily_budget_usd:
            raise BudgetExceeded("daily cloud budget reached")
        if self.spend_usd(month_start) >= self.settings.cloud_monthly_budget_usd:
            raise BudgetExceeded("monthly cloud budget reached")

    def _call(self, provider: ModelProvider, request: ModelRequest, model: str) -> ModelResult:
        digest = hashlib.sha256(
            json.dumps([request.system, request.prompt, request.schema], sort_keys=True).encode()
        ).hexdigest()
        call = ModelCall(
            purpose=request.purpose,
            provider=provider.name,
            model=model,
            prompt_sha256=digest,
            created_at=self._now,
        )
        try:
            result = provider.generate_json(request, model)
        except ModelError as exc:
            call.ok = False
            call.error = str(exc)[:500]
            self._record(call)
            raise
        call.provider = result.provider
        call.input_tokens = result.input_tokens
        call.output_tokens = result.output_tokens
        call.cost_usd = result.cost_usd
        call.latency_ms = result.latency_ms
        self._record(call)
        return result

    def _record(self, call: ModelCall) -> None:
        self.calls.append(call)
        if self.session is None:
            return
        self.session.add(call)
        self.session.flush()
        audit.record(
            self.session,
            actor="system",
            event="model_call",
            entity="model_call",
            entity_id=call.id,
            data={
                "purpose": call.purpose,
                "provider": call.provider,
                "model": call.model,
                "input_tokens": call.input_tokens,
                "output_tokens": call.output_tokens,
                "cost_usd": round(call.cost_usd, 6),
                "latency_ms": call.latency_ms,
                "prompt_sha256": call.prompt_sha256,
                "ok": call.ok,
                "error": call.error,
            },
            now=self._now,
        )
