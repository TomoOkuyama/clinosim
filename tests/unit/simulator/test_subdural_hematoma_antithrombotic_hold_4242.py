"""A subdural hematoma holds the home oral anticoagulant and antiplatelet (Issue #4242).

The subdural hematoma protocol declares ``medication_holds`` for every oral
anticoagulant and antiplatelet of the drug catalog, at admission and at
discharge (``applies_at_discharge``); the post-operative prophylactic
heparins the protocol itself orders are not held.
"""

from __future__ import annotations

from datetime import datetime

import numpy as np
import pytest

from clinosim.codes.drugs import all_drug_ids, drug_classes, drug_key
from clinosim.locale.loaders.medical_display import hold_reason_display
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.order.stop_marker import is_stop_marker
from clinosim.simulator.discharge_rx import _protocol_discharge_holds, build_discharge_rx
from clinosim.simulator.medication_pipeline import _generate_home_medication_orders

pytestmark = pytest.mark.unit

DISEASE = "subdural_hematoma"
ADMISSION = datetime(2026, 1, 1, 8, 0)
DISCHARGE = datetime(2026, 1, 8, 13, 30)

# Every catalog oral anticoagulant (vitamin K antagonist, DOAC) and antiplatelet.
ANTITHROMBOTICS = sorted(
    d for d in all_drug_ids() if {"anticoagulant.vka", "anticoagulant.doac", "antiplatelet"} & set(drug_classes(d))
)


def _held(entries) -> dict[str, dict]:
    return {drug_key(d): h for h in entries for d in h.get("drugs", [])}


def test_the_catalog_has_the_classes_this_test_reads() -> None:
    assert {"warfarin", "apixaban", "rivaroxaban", "aspirin", "clopidogrel"} <= set(ANTITHROMBOTICS)


@pytest.mark.parametrize("drug_id", ANTITHROMBOTICS)
def test_every_oral_antithrombotic_is_held_at_admission_and_discharge(drug_id: str) -> None:
    held = _held(load_disease_protocol(DISEASE).medication_holds)
    assert drug_id in held, f"{drug_id} is not held by the {DISEASE} protocol"
    assert held[drug_id].get("applies_at_discharge") is True
    assert drug_id in _protocol_discharge_holds(load_disease_protocol(DISEASE))


@pytest.mark.parametrize("drug_id", ["enoxaparin", "heparin"])
def test_prophylactic_heparins_are_not_held(drug_id: str) -> None:
    """The protocol orders enoxaparin as post-operative VTE prophylaxis."""
    assert drug_id not in _held(load_disease_protocol(DISEASE).medication_holds)


def test_every_hold_reason_has_a_japanese_display() -> None:
    holds = load_disease_protocol(DISEASE).medication_holds
    assert holds
    for hold in holds:
        reason = hold["reason"]
        ja = hold_reason_display(reason, "ja")
        assert ja and ja != reason and ja != hold_reason_display(reason, "en")


@pytest.mark.parametrize("home_med", ["Warfarin 3mg", "Apixaban 5mg", "Aspirin 100mg", "Clopidogrel 75mg"])
def test_the_home_antithrombotic_is_not_ordered_and_the_hold_is_logged(patient_factory, home_med: str) -> None:
    patient = patient_factory(current_meds=[home_med, "Amlodipine 5mg"], chronic_icds=["I48", "I25", "I10"])
    orders, _ = _generate_home_medication_orders(
        patient,
        encounter_id="ENC-1",
        admission_datetime=ADMISSION,
        attending_id="PR-1",
        rng=np.random.default_rng(0),
        disease_id=DISEASE,
        protocol=load_disease_protocol(DISEASE),
        country_key="us",
    )
    drug = home_med.split()[0]
    # Issue #4270: the hold writes the drug's stop marker, not an order to give it.
    assert [drug_key(o.display_name) for o in orders if not is_stop_marker(o)] == ["amlodipine"]
    holds = [e for e in patient.safety_skip_log if e.event_type == "hold"]
    assert [drug_key(e.candidate_drug) for e in holds] == [drug_key(drug)]
    assert holds[0].verdict.rule_id == f"medication-hold:{DISEASE}"
    assert holds[0].timestamp == ADMISSION.isoformat()


@pytest.mark.parametrize("country", ["us", "jp"])
@pytest.mark.parametrize("home_med", ["Warfarin 3mg", "Apixaban 5mg", "Aspirin 100mg", "Clopidogrel 75mg"])
def test_the_home_antithrombotic_is_not_prescribed_at_discharge(patient_factory, home_med: str, country: str) -> None:
    patient = patient_factory(current_meds=[home_med, "Amlodipine 5mg"], chronic_icds=["I48", "I25", "I10"])
    rx = build_discharge_rx(
        patient,
        DISEASE,
        load_disease_protocol(DISEASE),
        "PR-1",
        ADMISSION,
        np.random.default_rng(0),
        country_key=country,
        final_renal_function=1.0,
        discharge_datetime=DISCHARGE,
    )
    drug = drug_key(home_med.split()[0])
    prescribed = {drug_key(i["drug_name"]) for i in rx.items}
    assert "amlodipine" in prescribed
    assert drug not in prescribed
    holds = [e for e in patient.safety_skip_log if e.event_type == "hold" and drug_key(e.candidate_drug) == drug]
    assert [(e.verdict.rule_id, e.timestamp) for e in holds] == [("discharge-medication-hold", DISCHARGE.isoformat())]
