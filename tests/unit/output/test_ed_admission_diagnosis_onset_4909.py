"""Issue #4909: the encounter diagnosis of a stay admitted through the ED begins at the ED arrival,
so no order written in the ED is dated before the Condition it names as its reason."""

from __future__ import annotations

from datetime import datetime

import pytest

from clinosim.modules.output.fhir_r4.conditions.conditions import _build_conditions
from clinosim.modules.triage.engine import ed_arrival

pytestmark = pytest.mark.unit

ADMISSION = datetime(2026, 5, 1, 17, 11)


def _case(admit_source: str, visit: str = "J44.1", chronic: str = "J44") -> dict:
    return {
        "clinical_diagnosis": {"admission_diagnosis_code": visit, "discharge_diagnosis_code": visit},
        "encounters": [
            {
                "encounter_id": "enc-1",
                "encounter_type": "inpatient",
                "admit_source": admit_source,
                "status": "completed",
                "admission_datetime": ADMISSION.isoformat(),
                "discharge_datetime": "2026-05-04T11:00:00",
            }
        ],
        "patient": {"chronic_conditions": [{"code": chronic, "onset_date": "2015-01-01"}]},
    }


def _visit_condition(record: dict) -> dict:
    return next(c for c in _build_conditions(record, "PAT", "US") if c["code"]["coding"][0]["code"] == "J44.1")


def test_via_ed_stay_diagnosis_begins_at_the_ed_arrival() -> None:
    cond = _visit_condition(_case("emd"))
    onset = datetime.fromisoformat(cond["onsetDateTime"].replace("Z", "")).replace(tzinfo=None)
    assert onset == ed_arrival(ADMISSION)
    assert onset < ADMISSION
    # recorded at the admission, as the diagnosis is coded for the stay
    assert cond["recordedDate"].startswith("2026-05-01T17:11")


def test_direct_admission_diagnosis_keeps_the_admission_time() -> None:
    cond = _visit_condition(_case("physician_referral"))
    assert cond["onsetDateTime"].startswith("2026-05-01T17:11")
