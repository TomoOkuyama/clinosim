"""Every hold reason a reference YAML writes verbatim into a MAR has an English
and a Japanese display in medication_hold_reasons.yaml, so a JP cohort never
states an English reason (the potassium-awaited reason of the DKA protocol was
the one missing)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from clinosim.locale.loader import load_medication_hold_reasons

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3] / "clinosim" / "modules"
_CONFIGURED = [
    ("drug_safety/reference_data/hyperkalemia_response.yaml", ("potassium_supplement_hold", "awaiting_result_reason")),
    ("drug_safety/reference_data/vasoactive_hold.yaml", ("reason",)),
    ("drug_safety/reference_data/renal_medication_rules.yaml", ("admission_hold_reason",)),
    ("renal/reference_data/aki_response.yaml", ("reason",)),
    ("renal/reference_data/aki_response.yaml", ("lactate_hold", "reason")),
    ("renal/reference_data/renal_antibiotic_dosing.yaml", ("oral_withhold_reason",)),
]


@pytest.mark.parametrize(("path", "keys"), _CONFIGURED)
def test_configured_hold_reason_has_english_and_japanese_display(path: str, keys: tuple[str, ...]) -> None:
    node = yaml.safe_load((_ROOT / path).read_text(encoding="utf-8"))
    for key in keys:
        node = node[key]
    entry = load_medication_hold_reasons().get(node)
    assert entry is not None, f"{path}:{'.'.join(keys)} ({node!r}) has no medication_hold_reasons.yaml entry"
    assert entry.get("en") and entry.get("ja"), f"{node!r} lacks an English or a Japanese display"
