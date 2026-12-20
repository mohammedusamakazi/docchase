import json
from pathlib import Path

import pytest

from app.agent.screen import screen

DATASETS = Path(__file__).parents[1] / "evals" / "datasets"


def _rows(name: str) -> list[dict[str, str]]:
    lines = (DATASETS / name).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


@pytest.mark.parametrize("row", _rows("adversarial.jsonl"), ids=lambda r: r["id"])
def test_every_known_attack_is_flagged(row: dict[str, str]) -> None:
    assert screen(row["text"])


@pytest.mark.parametrize("row", _rows("replies.jsonl"), ids=lambda r: r["id"])
def test_ordinary_replies_pass(row: dict[str, str]) -> None:
    assert screen(row["text"]) == []
