"""Issue #4348: every dose text of a chemotherapy cycle states one amount, so
the structured dose parsed from it is the dose given, never the first number of
a compound ("400mg/m2 bolus + 2400mg/m2/46h") or of a list of alternatives
("1 vial (81mg TICE / 27mg Connaught)")."""

from __future__ import annotations

import re

import pytest

from clinosim.locale.loader import load_chemo_regimens
from clinosim.modules.order.absolute_dose import target_auc
from clinosim.modules.order.engine import parse_dose_string

pytestmark = pytest.mark.unit

# An amount with a dose unit, the units ``parse_dose_string`` reads.
_AMOUNT = re.compile(
    r"\d+(?:\.\d+)?\s*(?:mg|g|mcg|ug|mL|ml|L|IU|U|units?|%|puffs?|vials?|mEq)\b(?:\s*/\s*(?:m2|kg))?",
    re.IGNORECASE,
)
_KEYS = {
    "drug_name",
    "drug_id",
    "dose",
    "locale_dose",
    "route",
    "infusion_hours",
    "starts",
    "day",
}  # starts: Issue #4397, day: Issue #4620


def _dose_texts() -> list[tuple[str, str]]:
    out = []
    for name, regimen in (load_chemo_regimens().get("regimens") or {}).items():
        for entry in regimen.get("cycle_orders") or []:
            assert set(entry) <= _KEYS, (name, sorted(set(entry) - _KEYS))
            out.append((name, str(entry["dose"])))
            out.extend((f"{name}:{country}", str(dose)) for country, dose in (entry.get("locale_dose") or {}).items())
    return out


@pytest.mark.parametrize(("regimen", "dose"), _dose_texts())
def test_a_cycle_dose_text_states_one_amount(regimen: str, dose: str) -> None:
    amounts = _AMOUNT.findall(dose)
    if target_auc(dose) is not None:
        assert not amounts, (regimen, dose)
        return
    assert len(amounts) == 1, (regimen, dose, amounts)
    parsed = parse_dose_string(dose)
    assert parsed.get("dose_quantity") is not None, (regimen, dose)


def test_a_timed_infusion_states_its_hours() -> None:
    folfox = load_chemo_regimens()["regimens"]["FOLFOX"]["cycle_orders"]
    fluorouracil = [e for e in folfox if e.get("drug_id") == "fluorouracil" and not e.get("day")]
    assert [e.get("infusion_hours") for e in fluorouracil] == [None, 22]
