"""Maintenance-dialysis marker of CKD stage G5 persons (Issue #4644)."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.locale.loaders.clinical import load_maintenance_dialysis_share
from clinosim.modules.patient import dialysis_marker as dm
from clinosim.modules.patient.dialysis_marker import (
    dialysis_status_conditions,
    drawn_for_dialysis,
    has_ckd_g5,
    mark_maintenance_dialysis,
)
from clinosim.types.patient import ChronicCondition

pytestmark = pytest.mark.unit


def _g5() -> list[ChronicCondition]:
    return [ChronicCondition(code="N18", stage="CKD G5", onset_date=date(2015, 3, 4))]


def test_shares_are_the_cited_values() -> None:
    assert load_maintenance_dialysis_share("US") == 0.62
    assert load_maintenance_dialysis_share("JP") == 0.81
    assert load_maintenance_dialysis_share("XX") == 0.0


def test_only_g5_ckd_is_candidate() -> None:
    assert has_ckd_g5(_g5())
    assert not has_ckd_g5([ChronicCondition(code="N18", stage="CKD G4")])
    assert not has_ckd_g5([ChronicCondition(code="I10", stage="CKD G5")])
    person = SimpleNamespace(person_id="P-1", maintenance_dialysis=False)
    assert not mark_maintenance_dialysis(person, [ChronicCondition(code="N18", stage="CKD G4")], "US")


@pytest.mark.parametrize(("country", "share"), [("US", 0.62), ("JP", 0.81)])
def test_share_of_g5_persons_marked(country: str, share: float) -> None:
    n = 4000
    marked = sum(drawn_for_dialysis(f"POP-{i:05d}", country) for i in range(n))
    assert abs(marked / n - share) < 0.03


def test_deterministic_sticky_and_draws_no_random_stream() -> None:
    state = np.random.get_state()
    person = SimpleNamespace(person_id="POP-00042", maintenance_dialysis=False)
    first = mark_maintenance_dialysis(person, _g5(), "US")
    assert first == drawn_for_dialysis("POP-00042", "US")
    assert mark_maintenance_dialysis(person, _g5(), "US") == first
    assert all(np.array_equal(a, b) for a, b in zip(state, np.random.get_state(), strict=True))
    marked = SimpleNamespace(person_id="POP-00042", maintenance_dialysis=True)
    # a later stage restatement does not lift the mark
    assert mark_maintenance_dialysis(marked, [ChronicCondition(code="N18", stage="CKD G4")], "US")


def test_status_condition_is_z992_dated_like_the_ckd_problem() -> None:
    assert dialysis_status_conditions(_g5(), False) == []
    (z,) = dialysis_status_conditions(_g5(), True)
    assert (z.code, z.onset_date, z.stage, z.severity) == (dm.DIALYSIS_STATUS_CODE, date(2015, 3, 4), "", "")


def _chronic_dict(code: str, stage: str = "") -> dict:
    return {"code": code, "onset_date": "2015-03-04", "severity": "", "stage": stage}


@pytest.mark.parametrize(("country", "ckd_code"), [("US", "N18.6"), ("JP", "N18.5")])
def test_fhir_conditions_of_a_dialysis_patient(country: str, ckd_code: str) -> None:
    from clinosim.modules.output.fhir_r4.conditions.conditions import _build_conditions

    record = {
        "patient": {
            "sex": "M",
            "maintenance_dialysis": True,
            "chronic_conditions": [_chronic_dict("N18", "CKD G5"), _chronic_dict("Z99.2")],
        },
        "encounters": [],
    }
    codes = [c["code"]["coding"][0]["code"] for c in _build_conditions(record, "P-1", country)]
    assert codes == [ckd_code, "Z99.2"]
    record["patient"]["maintenance_dialysis"] = False
    del record["patient"]["chronic_conditions"][1]
    codes = [c["code"]["coding"][0]["code"] for c in _build_conditions(record, "P-1", country)]
    assert codes == ["N18.9"]


def test_earlier_records_of_a_dialysis_patient_code_the_same_problem() -> None:
    """The CKD problem is one Condition across the patient's records: a record
    written before the marker is set codes it N18.6 once a later record carries Z99.2."""
    from clinosim.modules.output.fhir_r4.conditions.conditions import _build_conditions

    record = {
        "patient": {"sex": "M", "chronic_conditions": [_chronic_dict("N18")]},
        "encounters": [],
    }
    codes = [
        c["code"]["coding"][0]["code"] for c in _build_conditions(record, "P-1", "US", {"Z99.2": "2024-01-23T10:17:00"})
    ]
    assert codes == ["N18.6"]
