"""Model providers behind one small interface: JSON in a fixed schema, optionally with images.

- `OllamaProvider`: local open-weight models (default). Nothing leaves the machine.
- `ClaudeProvider`: opt-in. Claude through the Claude API, the business's own Amazon Bedrock
  account, or its own Google Vertex AI project.

Every call asks for output that matches a JSON schema, so callers get validated data, not prose.
"""

from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.config import Settings


@dataclass(frozen=True)
class Image:
    data: bytes
    media_type: str  # image/png | image/jpeg | image/webp


@dataclass
class ModelRequest:
    purpose: str  # extract | interpret
    system: str
    prompt: str
    schema: dict[str, Any]
    images: list[Image] = field(default_factory=list)
    max_tokens: int = 4000


@dataclass
class ModelResult:
    data: dict[str, Any]
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0


class ModelError(RuntimeError):
    """The model could not produce a usable answer. Callers route the item to a person."""


class ModelRefused(ModelError):
    pass


class BudgetExceeded(ModelError):
    pass


class ModelProvider(Protocol):
    name: str

    def generate_json(self, request: ModelRequest, model: str) -> ModelResult: ...


def _parse_json(text: str) -> dict[str, Any]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ModelError(f"model returned invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ModelError("model returned JSON that is not an object")
    return data


# ---------------------------------------------------------------- local (Ollama)


class OllamaProvider:
    name = "ollama"

    def __init__(self, base_url: str, timeout_seconds: float) -> None:
        self._client = httpx.Client(base_url=base_url, timeout=timeout_seconds)

    def generate_json(self, request: ModelRequest, model: str) -> ModelResult:
        user: dict[str, Any] = {"role": "user", "content": request.prompt}
        if request.images:
            user["images"] = [base64.b64encode(i.data).decode("ascii") for i in request.images]
        body = {
            "model": model,
            "messages": [{"role": "system", "content": request.system}, user],
            "format": request.schema,  # Ollama constrains decoding to this JSON schema
            "stream": False,
            "think": False,
            "options": {"temperature": 0, "num_predict": request.max_tokens},
        }
        started = time.monotonic()
        try:
            response = self._client.post("/api/chat", json=body)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ModelError(f"local model call failed: {exc}") from exc
        payload = response.json()
        return ModelResult(
            data=_parse_json(payload["message"]["content"]),
            provider=self.name,
            model=model,
            input_tokens=int(payload.get("prompt_eval_count", 0)),
            output_tokens=int(payload.get("eval_count", 0)),
            latency_ms=int((time.monotonic() - started) * 1000),
        )


# ---------------------------------------------------------------- cloud (Claude), opt-in

# USD per million tokens (input, output) on the Claude API. Bedrock and Vertex bill separately;
# override with DOCCHASE_CLOUD_PRICES if you run there.
CLAUDE_PRICES: dict[str, tuple[float, float]] = {
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}


class ClaudeProvider:
    name = "claude"

    def __init__(self, settings: Settings, prices: dict[str, tuple[float, float]] | None = None):
        import anthropic  # optional dependency: requirements-cloud.txt

        self._anthropic = anthropic
        self._platform = settings.cloud_provider
        self._prices = {**CLAUDE_PRICES, **settings.cloud_prices, **(prices or {})}
        if self._platform == "bedrock":
            self._client: Any = anthropic.AnthropicBedrockMantle(aws_region=settings.aws_region)
        elif self._platform == "vertex":
            self._client = anthropic.AnthropicVertex(
                project_id=settings.vertex_project, region=settings.vertex_region
            )
        else:
            self._client = anthropic.Anthropic()  # ANTHROPIC_API_KEY from the environment

    def _model_id(self, model: str) -> str:
        return f"anthropic.{model}" if self._platform == "bedrock" else model

    def generate_json(self, request: ModelRequest, model: str) -> ModelResult:
        anthropic = self._anthropic
        content: list[dict[str, Any]] = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": image.media_type,
                    "data": base64.standard_b64encode(image.data).decode("ascii"),
                },
            }
            for image in request.images
        ]
        content.append({"type": "text", "text": request.prompt})
        kwargs: dict[str, Any] = {
            "model": self._model_id(model),
            "max_tokens": request.max_tokens,
            "system": request.system,
            "messages": [{"role": "user", "content": content}],
            # Short, structured tasks: low effort keeps cost and latency down.
            "output_config": {
                "effort": "low",
                "format": {"type": "json_schema", "schema": request.schema},
            },
        }
        started = time.monotonic()
        try:
            if self._platform == "anthropic" and model.startswith("claude-sonnet-5-5"):
                # Server-side refusal fallback (Claude API only). Elsewhere a refusal goes to a
                # person, which is the safe outcome for this workload.
                response = self._client.beta.messages.create(
                    **kwargs, betas=["server-side-fallback-2026-07-01"], fallbacks="default"
                )
            else:
                response = self._client.messages.create(**kwargs)
        except anthropic.RateLimitError as exc:
            raise ModelError("cloud model rate limited after retries") from exc
        except anthropic.APIStatusError as exc:
            raise ModelError(f"cloud model error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise ModelError("cloud model unreachable") from exc

        if response.stop_reason == "refusal":
            raise ModelRefused("cloud model declined the request")
        if response.stop_reason == "max_tokens":
            raise ModelError("cloud model output was cut off")
        text = next((b.text for b in response.content if b.type == "text"), "")
        usage = response.usage
        price_in, price_out = self._prices.get(model, (0.0, 0.0))
        cost = (usage.input_tokens * price_in + usage.output_tokens * price_out) / 1_000_000
        return ModelResult(
            data=_parse_json(text),
            provider=f"claude-{self._platform}",
            model=model,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cost_usd=cost,
            latency_ms=int((time.monotonic() - started) * 1000),
        )
