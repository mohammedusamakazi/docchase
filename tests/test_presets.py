from pathlib import Path

import pytest

from app.config import load_preset

PRESETS = Path(__file__).parents[1] / "config" / "presets"


@pytest.mark.parametrize("name", ["ca-firm", "distributor", "builder"])
def test_presets_load_and_render(name):
    preset = load_preset(name, PRESETS)
    assert preset.autonomy == {}, "every business starts in shadow mode"
    for key in ("documents_reminder", "payment_reminder", "approval_request"):
        assert key in preset.templates
    reminder = preset.templates["payment_reminder"]
    for language in ("en", "hi", "hinglish"):
        text = reminder.render(
            language,
            {
                "name": "A",
                "amount": "1",
                "invoices": "X",
                "link": "L",
                "business": preset.business_name,
            },
        )
        assert "{" not in text
        assert set(reminder.params) <= {"name", "amount", "invoices", "link", "business"}
