"""Issue #4339: the record invariant ``medication.repeat_of_running_order``.

A later order of one drug with the regimen of the order that still runs
changes nothing (medication-lifecycle spec section 3); an order at another
regimen, after a stop marker, after the earlier order ended, a one-time dose
and a cancelled order are not repeats. The FHIR reader compares the regimen the
first dosage states.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from tests.invariants import registry
from tests.invariants.cif import RecordView, sample_medication_order, sample_record
from tests.invariants.fhir import _regimen

pytestmark = pytest.mark.unit

RULE = "medication.repeat_of_running_order"
_REGIMEN = {"dose_quantity": 1.0, "dose_unit": "g", "route": "IV", "frequency": "Q8H"}


def _repeats(record: dict[str, Any]) -> list[str]:
    view = RecordView.of(record, date(2026, 6, 30), {})
    return [v.item for v in registry.check_record(view) if v.rule == RULE]


def _on_meropenem(*later: dict[str, Any]) -> dict[str, Any]:
    rec = sample_record()
    rec["orders"] += [sample_medication_order("MERO1", "2025-08-01T12:00:00", "meropenem", **_REGIMEN), *later]
    return rec


def test_a_later_order_at_the_running_regimen_is_a_repeat() -> None:
    later = sample_medication_order("MERO2", "2025-08-02T10:00:00", "meropenem", **_REGIMEN)
    assert _repeats(_on_meropenem(later)) == ["meropenem MERO1+MERO2"]


def test_the_supersede_end_at_the_later_order_still_counts_as_running() -> None:
    rec = _on_meropenem(sample_medication_order("MERO2", "2025-08-02T10:00:00", "meropenem", **_REGIMEN))
    rec["orders"][-2]["end_datetime"] = "2025-08-02T10:00:00"
    rec["orders"][-1]["prior_order_id"] = "MERO1"
    assert _repeats(rec) == ["meropenem MERO1+MERO2"]


@pytest.mark.parametrize(
    "later",
    [
        sample_medication_order("MERO2", "2025-08-02T10:00:00", "meropenem", **{**_REGIMEN, "dose_quantity": 2.0}),
        sample_medication_order("MERO2", "2025-08-02T10:00:00", "meropenem", **{**_REGIMEN, "frequency": "Q12H"}),
        sample_medication_order("MERO2", "2025-08-02T10:00:00", "meropenem", single_dose=True, **_REGIMEN),
        sample_medication_order("MERO2", "2025-08-02T10:00:00", "meropenem", status="cancelled", **_REGIMEN),
        sample_medication_order("MERO2", "2025-08-02T10:00:00", "meropenem"),
    ],
    ids=["another dose", "another frequency", "one-time dose", "cancelled", "no stated dose"],
)
def test_a_change_or_an_uncompared_order_is_not_a_repeat(later: dict[str, Any]) -> None:
    assert _repeats(_on_meropenem(later)) == []


def test_an_order_after_a_stop_or_the_end_of_the_earlier_is_not_a_repeat() -> None:
    stop = sample_medication_order("STOP", "2025-08-02T08:00:00", "meropenem", display_name="DISCONTINUE: Meropenem")
    later = sample_medication_order("MERO2", "2025-08-02T10:00:00", "meropenem", **_REGIMEN)
    assert _repeats(_on_meropenem(stop, later)) == []
    rec = _on_meropenem(later)
    rec["orders"][-2]["end_datetime"] = "2025-08-02T09:00:00"
    assert _repeats(rec) == []


def test_the_fhir_regimen_is_the_first_dosage_dose_route_and_timing() -> None:
    mr = {
        "dosageInstruction": [
            {
                "doseAndRate": [{"doseQuantity": {"value": 1, "unit": "g"}}],
                "route": {"coding": [{"code": "47625008"}]},
                "timing": {"repeat": {"frequency": 1, "period": 8, "periodUnit": "h"}},
            }
        ]
    }
    assert _regimen(mr) == [1, "g", "47625008", "", [1, 8, "h"]]
    assert _regimen({"dosageInstruction": [{"text": "as directed"}]}) is None


def test_a_discharge_prescription_is_not_compared() -> None:
    mr = {
        "category": [{"coding": [{"code": "discharge"}]}],
        "dosageInstruction": [{"doseAndRate": [{"doseQuantity": {"value": 5, "unit": "mg"}}]}],
    }
    assert _regimen(mr) is None
