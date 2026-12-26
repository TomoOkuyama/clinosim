"""A restated CKD stage is kept by later records until the eGFR restates it
again, and the severity score follows it (Issue #4764)."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from clinosim.modules.longitudinal.stage_refresh import refresh_stages_from_labs
from clinosim.modules.patient.activator import STAGE_SEVERITY
from clinosim.types.patient import ChronicCondition

pytestmark = pytest.mark.unit


def test_a_mixed_window_does_not_take_a_restated_stage_back(patient_factory) -> None:
    patient = patient_factory(
        patient_id="P1",
        date_of_birth=date(1950, 1, 1),
        chronic_conditions=[ChronicCondition(code="N18", stage="CKD G3b", severity_score=0.5)],
    )

    def visit(egfr: float, day: str) -> SimpleNamespace:
        at = f"{day}T09:00:00"
        return SimpleNamespace(
            patient=patient,
            encounters=[{"encounter_id": at, "admission_datetime": at, "discharge_datetime": at}],
            lab_results=[{"lab_name": "eGFR", "value": egfr, "unit": "mL/min/1.73m2", "result_datetime": at}],
        )

    # Two results below 30 more than 90 days apart restate G4; the later
    # window holds one result of 35, which restates nothing.
    records = [visit(25.0, "2025-01-10"), visit(26.0, "2025-05-01"), visit(35.0, "2025-08-15")]
    refresh_stages_from_labs(SimpleNamespace(records=records))

    conditions = [r.patient.chronic_conditions[0] for r in records]
    assert [c.stage for c in conditions] == ["CKD G3b", "CKD G4", "CKD G4"]
    assert conditions[-1].severity_score == STAGE_SEVERITY["N18"]["CKD G4"]
    assert conditions[0].severity_score == 0.5
