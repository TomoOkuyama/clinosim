"""Issue #4477: a stay still open at the snapshot keeps its diagnosis Conditions.

A delivery admitted two days before the end of the simulated window is
discharged after it. Its Conditions were built with the discharge as
``abatementDateTime``; the snapshot gate read that future end as a future
event and dropped the Conditions, while the stay's ClinicalImpressions kept
``problem`` references to them. At the snapshot the patient is still
admitted, so the diagnosis is active and has not abated: the Condition stays,
without the future end, and every reference to it resolves.
"""

from __future__ import annotations

import copy
from types import SimpleNamespace

import pytest

from clinosim.modules.output.fhir_r4.builder import (
    _drop_entries_after_snapshot,
    _reconcile_conditions_at_snapshot,
)
from clinosim.modules.output.fhir_r4.conditions.clinical_impression import _bb_clinical_impressions
from clinosim.modules.output.fhir_r4.conditions.conditions import _build_conditions

pytestmark = pytest.mark.unit

SNAP = "2025-01-01"


# A delivery admitted two days before the snapshot, discharged after it.
OPEN_DELIVERY_STAY: dict = {
    "patient": {"sex": "F", "chronic_conditions": []},
    "encounters": [
        {
            "encounter_id": "ENC-1",
            "encounter_type": "inpatient",
            "status": "completed",
            "admission_datetime": "2024-12-30T09:09:00",
            "discharge_datetime": "2025-01-03T10:09:00",
            "attending_physician_id": "DR-1",
        }
    ],
    "clinical_diagnosis": {
        "admission_diagnosis_code": "O82",
        "discharge_diagnosis_code": "O82",
        "secondary_diagnosis_codes": ["Z37.0"],
        "working_diagnoses": [],
    },
    "extensions": {
        "clinical_impressions": [
            {
                "impression_id": f"ci-ENC-1-{d}",
                "encounter_id": "ENC-1",
                "date": f"2024-12-3{d}T10:09:00",
                "description": "Day",
                "practitioner_id": "DR-1",
            }
            for d in range(2)
        ]
    },
}


def _entries(country: str) -> list[dict]:
    record = copy.deepcopy(OPEN_DELIVERY_STAY)
    ctx = SimpleNamespace(record=record, country=country, patient_id="pt-1", primary_enc_id="ENC-1")
    resources = _build_conditions(record, "pt-1", country) + _bb_clinical_impressions(ctx)
    return [{"resource": r} for r in resources]


def _snapshot_view(country: str) -> list[dict]:
    entries = _entries(country)
    _reconcile_conditions_at_snapshot(entries, SNAP, "ja" if country == "jp" else "en")
    kept, _dropped, _scrubbed = _drop_entries_after_snapshot(entries, SNAP)
    return [e["resource"] for e in kept]


@pytest.mark.parametrize("country", ["us", "jp"])
def test_every_condition_reference_of_an_open_stay_resolves(country: str) -> None:
    resources = _snapshot_view(country)
    declared = {f"Condition/{r['id']}" for r in resources if r["resourceType"] == "Condition"}
    problems = [
        p["reference"] for r in resources if r["resourceType"] == "ClinicalImpression" for p in r.get("problem", [])
    ]
    assert problems, "the impressions name the stay's problem"
    assert set(problems) <= declared


@pytest.mark.parametrize("country", ["us", "jp"])
def test_an_open_stays_diagnosis_is_active_and_not_abated(country: str) -> None:
    built = {r["id"] for r in (e["resource"] for e in _entries(country)) if r["resourceType"] == "Condition"}
    conditions = [r for r in _snapshot_view(country) if r["resourceType"] == "Condition"]
    assert {c["id"] for c in conditions} == built
    for cond in conditions:
        assert "abatementDateTime" not in cond
        assert cond["clinicalStatus"]["coding"][0]["code"] == "active"


def test_an_end_on_or_before_the_snapshot_is_kept() -> None:
    cond = {
        "resourceType": "Condition",
        "id": "cond-1",
        "clinicalStatus": {"coding": [{"code": "resolved"}]},
        "onsetDateTime": "2024-12-20T09:00:00Z",
        "abatementDateTime": "2025-01-01T08:00:00Z",
    }
    entries = [{"resource": cond}]
    _reconcile_conditions_at_snapshot(entries, SNAP, "en")
    assert cond["abatementDateTime"] == "2025-01-01T08:00:00Z"
    assert cond["clinicalStatus"]["coding"][0]["code"] == "resolved"


def test_a_condition_recorded_after_the_snapshot_is_still_dropped() -> None:
    cond = {
        "resourceType": "Condition",
        "id": "cond-2",
        "clinicalStatus": {"coding": [{"code": "resolved"}]},
        "onsetDateTime": "2025-01-02T09:00:00Z",
        "abatementDateTime": "2025-01-03T08:00:00Z",
    }
    entries = [{"resource": cond}]
    _reconcile_conditions_at_snapshot(entries, SNAP, "en")
    kept, dropped, _ = _drop_entries_after_snapshot(entries, SNAP)
    assert kept == [] and dropped == {"Condition": 1}


def test_a_problem_whose_condition_is_dropped_is_scrubbed() -> None:
    cond = {"resourceType": "Condition", "id": "cond-3", "recordedDate": "2025-01-02T09:00:00Z"}
    impression = {
        "resourceType": "ClinicalImpression",
        "id": "ci-1",
        "effectiveDateTime": "2024-12-31T09:00:00Z",
        "problem": [{"reference": "Condition/cond-3"}],
    }
    kept, _dropped, scrubbed = _drop_entries_after_snapshot([{"resource": cond}, {"resource": impression}], SNAP)
    assert [e["resource"]["id"] for e in kept] == ["ci-1"]
    assert impression["problem"] == [] and scrubbed == 1
