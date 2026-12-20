"""Run the eval suites against a model profile and enforce the release gates.

    python -m evals.run --profile ci            # small local models (GitHub runner, CPU)
    python -m evals.run --profile office        # the models an office machine runs
    python -m evals.run --profile cloud         # Claude, needs ANTHROPIC_API_KEY (manual only)

Writes evals/out/results.json and a Markdown table (also to $GITHUB_STEP_SUMMARY in CI), and exits
non-zero if any gate fails or any metric drops more than the allowed regression versus
evals/baseline.json.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import yaml

from app.ai.router import ModelRouter
from app.config import Settings
from evals import suites

ROOT = Path(__file__).parent
OUT = ROOT / "out"


def router_for(profile: dict[str, Any]) -> ModelRouter:
    settings = Settings(
        model_provider="ollama",
        ollama_url=os.environ.get("DOCCHASE_OLLAMA_URL", "http://localhost:11434"),
        text_model=profile["text_model"],
        vision_model=profile["vision_model"],
        cloud_enabled=profile.get("cloud", False),
        local_seconds_per_document=float(profile.get("request_timeout_seconds", 600)),
        cloud_daily_budget_usd=float(profile.get("budget_usd", 5)),
        cloud_monthly_budget_usd=float(profile.get("budget_usd", 5)),
    )
    return ModelRouter(None, settings)


def check(
    metrics: dict[str, Any], gates: dict[str, Any], baseline: dict[str, Any], max_regression: float
) -> list[str]:
    failures = []
    for path, rule in gates.items():
        suite, name = path.split(".", 1)
        value = metrics.get(suite, {}).get(name)
        if value is None:
            failures.append(f"{path}: missing")
            continue
        if "min" in rule and value < rule["min"]:
            failures.append(f"{path} = {value} below the gate {rule['min']}")
        if "max" in rule and value > rule["max"]:
            failures.append(f"{path} = {value} above the gate {rule['max']}")
        base = baseline.get(suite, {}).get(name)
        if isinstance(base, (int, float)) and "min" in rule and value < base - max_regression:
            failures.append(f"{path} = {value} regressed from baseline {base}")
    return failures


def markdown(profile: str, metrics: dict[str, Any], failures: list[str], seconds: float) -> str:
    lines = [f"## Evals ({profile} profile)", "", "| Suite | Metric | Value |", "|---|---|---|"]
    for suite, values in metrics.items():
        for name, value in values.items():
            if not name.startswith("_") and not isinstance(value, (dict, list)):
                lines.append(f"| {suite} | {name} | {value} |")
    rounds = metrics.get("documents", {}).get("auto_accept_rate_by_round")
    if rounds:
        lines += [
            "",
            "Auto-accept rate by document number from the same supplier (track record "
            "builds as staff confirm documents): "
            + ", ".join(f"#{int(k) + 1}: {v:.0%}" for k, v in rounds.items()),
        ]
    lines += ["", "**Gates:** " + ("all passed" if not failures else "FAILED"), ""]
    lines += [f"- {f}" for f in failures]
    lines += ["", f"_Ran in {seconds / 60:.1f} min._"]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", default="ci")
    parser.add_argument("--suites", default="documents,replies,adversarial")
    parser.add_argument("--update-baseline", action="store_true")
    args = parser.parse_args()

    config = yaml.safe_load((ROOT / "gates.yaml").read_text(encoding="utf-8"))
    profile = config["profiles"][args.profile]
    router = router_for(profile)
    started = time.monotonic()
    metrics: dict[str, Any] = {}
    selected = args.suites.split(",")
    if "documents" in selected:
        docs: dict[str, Any] = {}
        records: list[dict[str, Any]] = []
        for preset in profile["presets"]:
            result = suites.documents_suite(
                router, preset, profile["suppliers"], profile["documents_per_supplier"]
            )
            records += result.pop("_records")
            docs[preset] = result
        metrics["documents"] = _merge(docs)
        metrics["calibration"] = suites.calibration_suite(records)
    if "replies" in selected:
        metrics["replies"] = suites.replies_suite(router, profile.get("replies_limit"))
    if "adversarial" in selected:
        metrics["adversarial"] = suites.adversarial_suite(router)
    metrics["cost"] = {
        "model_calls": len(router.calls),
        "cloud_cost_usd": round(sum(c.cost_usd or 0.0 for c in router.calls), 4),
    }

    baseline_path = ROOT / "baseline.json"
    baseline = json.loads(baseline_path.read_text()) if baseline_path.exists() else {}
    gates = {k: v for k, v in profile["gates"].items() if k.split(".")[0] in metrics}
    failures = check(
        metrics,
        gates,
        baseline.get(args.profile, {}),
        float(profile.get("max_regression", config.get("max_regression", 0.02))),
    )
    report = markdown(args.profile, metrics, failures, time.monotonic() - started)

    OUT.mkdir(exist_ok=True)
    (OUT / "results.json").write_text(json.dumps(metrics, indent=2, default=str))
    (OUT / "summary.md").write_text(report)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(report + "\n")
    print(report)
    if args.update_baseline and not failures:
        baseline[args.profile] = {
            s: {k: v for k, v in m.items() if isinstance(v, (int, float))}
            for s, m in metrics.items()
        }
        baseline_path.write_text(json.dumps(baseline, indent=2) + "\n")
    return 1 if failures else 0


def _merge(per_preset: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Overall document metrics weighted by document count, plus per-preset detail."""
    total = sum(m["documents"] for m in per_preset.values())
    merged: dict[str, Any] = {"documents": total}
    for key in (
        "doc_type_accuracy",
        "field_accuracy",
        "critical_field_accuracy",
        "auto_accept_rate",
    ):
        merged[key] = round(sum(m[key] * m["documents"] for m in per_preset.values()) / total, 4)
    auto = sum(m["auto_accepted_critical_fields"] for m in per_preset.values())
    errors = sum(
        m["auto_accepted_critical_error_rate"] * m["auto_accepted_critical_fields"]
        for m in per_preset.values()
    )
    merged["auto_accepted_critical_fields"] = auto
    merged["auto_accepted_critical_error_rate"] = round(errors / auto, 4) if auto else 0.0
    rounds: dict[str, list[float]] = {}
    for m in per_preset.values():
        for k, v in m["auto_accept_rate_by_round"].items():
            rounds.setdefault(k, []).append(v)
    merged["auto_accept_rate_by_round"] = {k: round(sum(v) / len(v), 4) for k, v in rounds.items()}
    merged["by_preset"] = per_preset
    return merged


if __name__ == "__main__":
    sys.exit(main())
