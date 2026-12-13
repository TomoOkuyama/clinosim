"""Issue #4877: the newborn's birth diagnosis follows the mode of delivery.

ICD-10-CM splits Z38.0 into Z38.00 (delivered vaginally) and Z38.01 (delivered
by cesarean); WHO ICD-10 (the JP cohort) has no such split, so JP keeps Z38.0.
"""

from __future__ import annotations

from datetime import datetime

import numpy as np
import pytest

from clinosim.locale.loaders.demographics import map_diagnosis_code
from clinosim.modules.staff.engine import StaffRoster
from clinosim.simulator.perinatal import simulate_delivery_encounter
from clinosim.types.patient import PatientProfile
from tests.factories.delivery import force_delivery_mode

pytestmark = pytest.mark.unit


def _newborn(country: str, mode: str, monkeypatch: pytest.MonkeyPatch):
    force_delivery_mode(monkeypatch, mode)
    records = simulate_delivery_encounter(
        patient=PatientProfile(patient_id="POP-000001", sex="F", age=28),
        visit_date=datetime(2024, 7, 15, 10, 0),
        roster=StaffRoster(),
        rng=np.random.default_rng(42),
        country=country,
        hospital_ops={},
    )
    return records[1]


@pytest.mark.parametrize(
    ("country", "mode", "emitted"),
    [
        ("US", "cesarean", "Z38.01"),
        ("US", "vaginal", "Z38.00"),
        ("JP", "cesarean", "Z38.0"),
        ("JP", "vaginal", "Z38.0"),
    ],
)
def test_newborn_birth_code_follows_delivery_mode(
    country: str, mode: str, emitted: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec = _newborn(country, mode, monkeypatch)
    cd = rec.clinical_diagnosis
    assert map_diagnosis_code(cd.discharge_diagnosis_code, country) == emitted
    assert map_diagnosis_code(cd.admission_diagnosis_code, country) == emitted
    assert emitted in {map_diagnosis_code(c.code, country) for c in rec.patient.perinatal_history}
    assert map_diagnosis_code(rec.condition_event.ground_truth_diseases[0], country) == emitted
