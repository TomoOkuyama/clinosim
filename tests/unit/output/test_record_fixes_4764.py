"""Record fixes of the cohort reviews (Issues #4764, #4765): phased prescriptions, the influenza vaccine coding and
the ED triage level of a stroke."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from clinosim.modules.output.fhir_r4.medications.medications import (
    _apply_influenza_vaccine_cvx,
    _build_discharge_medication_request,
)
from clinosim.modules.triage.engine import condition_triage_bounds


@pytest.mark.unit
@pytest.mark.parametrize("country", ["US", "JP"])
def test_phased_prescription_states_each_phase(country: str) -> None:
    item = {
        "drug_name": "Rivaroxaban",
        "dose": "15mg PO BID x14 days, then 20mg PO daily",
        "route": "PO",
        "frequency": "daily",
        "duration_days": 30,
    }
    resource = _build_discharge_medication_request(
        item, "P-1", country, "ENC-1", "inpatient", 1, "2026-01-01T10:00:00+00:00"
    )
    first, second = resource["dosageInstruction"]
    assert (first["sequence"], second["sequence"]) == (1, 2)
    assert first["doseAndRate"][0]["doseQuantity"]["value"] == 15
    assert first["timing"]["repeat"]["frequency"] == 2
    assert first["timing"]["repeat"]["boundsDuration"]["value"] == 14
    assert second["doseAndRate"][0]["doseQuantity"]["value"] == 20
    assert second["timing"]["repeat"]["frequency"] == 1
    assert "quantity" not in resource["dispenseRequest"]


@pytest.mark.unit
@pytest.mark.parametrize(("authored", "cvx"), [("2026-10-01", "140"), ("2023-10-01", "150")])
def test_us_influenza_vaccine_order_is_coded(authored: str, cvx: str) -> None:
    resource = {"medicationCodeableConcept": {"text": "influenza"}, "authoredOn": authored}
    _apply_influenza_vaccine_cvx(resource, "US")
    assert [c["code"] for c in resource["medicationCodeableConcept"]["coding"]] == [cvx]


@pytest.mark.unit
@pytest.mark.parametrize("disease", ["cerebral_infarction", "hemorrhagic_stroke"])
def test_acute_stroke_is_triage_level_1_or_2(disease: str) -> None:
    record = SimpleNamespace(condition_event=SimpleNamespace(ground_truth_diseases=[disease]))
    assert condition_triage_bounds(record) == (1, 2)
