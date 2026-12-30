"""A dose held to discharge states the potassium that started the hold, not the
latest one (Issue #4764); a dose held only while the potassium is high states the
latest one."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from clinosim.modules.drug_safety.hyperkalemia import PotassiumHold
from clinosim.modules.drug_safety.mar_holds import MarHolds, mar_hold_reason

pytestmark = pytest.mark.unit

_DOSE = datetime(2026, 3, 2, 8, 0)


def _holds(latest: float) -> MarHolds:
    since = _DOSE - timedelta(days=3)
    hold = PotassiumHold(hold_start=since, value=6.4, history=((since, 6.4), (_DOSE - timedelta(hours=2), latest)))
    return MarHolds(infusions=(), vasoactive_rule=None, potassium=hold, aki=None, lactate=None)


@pytest.mark.parametrize("drug", ["Enalapril 5mg PO daily", "Losartan 50mg PO daily", "Spironolactone 25mg PO daily"])
def test_a_dose_held_to_discharge_states_the_triggering_potassium(drug: str) -> None:
    assert mar_hold_reason(drug, _DOSE, _holds(4.6)) == "K 6.4 mmol/L"


def test_digoxin_states_the_latest_potassium() -> None:
    assert mar_hold_reason("Digoxin 0.125mg PO daily", _DOSE, _holds(6.1)) == "K 6.1 mmol/L"
    assert mar_hold_reason("Digoxin 0.125mg PO daily", _DOSE, _holds(4.6)) is None
