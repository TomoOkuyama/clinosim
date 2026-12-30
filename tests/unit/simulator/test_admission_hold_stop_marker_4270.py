"""Issue #4270: a disease-protocol admission hold of a home medication is a
typed stop event.

``_generate_home_medication_orders`` orders nothing of a home medication the
protocol's ``medication_holds`` hold and logs the hold; it now also writes the
stop marker of the drug at the admission time (``stop_marker_order``, reason
``admission_hold``, no order stopped), so the in-effect medication list ends
the drug's effect after its washout. A hold whose reason records a change of
route (the oral diuretic of an acute heart-failure admission, replaced by IV
furosemide) does not stop the drug and writes no marker.
"""

from __future__ import annotations

from datetime import datetime

import numpy as np
import pytest

from clinosim.codes.drugs import drug_key
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.observation.engine import load_medication_effect_washout_days, medications_in_effect
from clinosim.modules.order.stop_marker import (
    STOP_REASON_ADMISSION_HOLD,
    STOP_REASONS,
    is_complication_hold,
    is_stop_marker,
    is_stop_order_id,
    stopped_drug,
)
from clinosim.simulator.medication_pipeline import _generate_home_medication_orders

pytestmark = pytest.mark.unit

ADMISSION = datetime(2026, 1, 1, 8, 0)


def _orders(patient, disease_id: str):
    orders, _ = _generate_home_medication_orders(
        patient,
        encounter_id="ENC-1",
        admission_datetime=ADMISSION,
        attending_id="PR-1",
        rng=np.random.default_rng(0),
        disease_id=disease_id,
        protocol=load_disease_protocol(disease_id),
        country_key="us",
    )
    return orders


def test_admission_hold_is_a_stop_reason() -> None:
    assert STOP_REASON_ADMISSION_HOLD == "admission_hold"
    assert STOP_REASON_ADMISSION_HOLD in STOP_REASONS


@pytest.mark.parametrize("disease_id", ["subdural_hematoma", "hemorrhagic_stroke"])
@pytest.mark.parametrize("home_med", ["Warfarin 3mg", "Apixaban 5mg", "Aspirin 100mg"])
def test_the_held_home_antithrombotic_gets_an_admission_stop_marker(
    patient_factory, disease_id: str, home_med: str
) -> None:
    patient = patient_factory(current_meds=[home_med, "Amlodipine 5mg"], chronic_icds=["I48", "I25", "I10"])
    orders = _orders(patient, disease_id)
    drug = home_med.split()[0]
    markers = [o for o in orders if is_stop_marker(o)]
    given = [o for o in orders if not is_stop_marker(o)]
    assert [drug_key(o.display_name) for o in given] == ["amlodipine"]
    assert len(markers) == 1
    marker = markers[0]
    assert drug_key(stopped_drug(marker)) == drug_key(drug)
    assert (marker.stop_reason, marker.stops_order_id) == (STOP_REASON_ADMISSION_HOLD, "")
    assert marker.ordered_datetime == ADMISSION
    assert is_stop_order_id(marker) and "-STOP-D0-" in marker.order_id
    assert not is_complication_hold(marker)
    assert marker.patient_id == patient.patient_id
    # The hold is still logged for the narrative.
    holds = [e for e in patient.safety_skip_log if e.event_type == "hold"]
    assert [drug_key(e.candidate_drug) for e in holds] == [drug_key(drug)]


def test_two_held_drugs_get_two_markers_with_distinct_ids(patient_factory) -> None:
    patient = patient_factory(current_meds=["Warfarin 3mg", "Aspirin 100mg"], chronic_icds=["I48", "I25"])
    markers = [o for o in _orders(patient, "subdural_hematoma") if is_stop_marker(o)]
    assert sorted(drug_key(stopped_drug(m)) for m in markers) == ["aspirin", "warfarin"]
    assert len({m.order_id for m in markers}) == 2


def test_a_route_switch_hold_writes_no_marker(patient_factory) -> None:
    """The acute heart-failure hold of the oral diuretic records a change of
    route (``medication_hold_reasons.yaml`` ``change``), not a stop."""
    patient = patient_factory(current_meds=["Furosemide 20mg", "Amlodipine 5mg"], chronic_icds=["I50", "I10"])
    orders = _orders(patient, "heart_failure_exacerbation")
    assert not any(is_stop_marker(o) for o in orders)
    assert [drug_key(e.candidate_drug) for e in patient.safety_skip_log if e.event_type == "hold"] == ["furosemide"]


def test_a_home_medication_not_held_gets_no_marker(patient_factory) -> None:
    patient = patient_factory(current_meds=["Amlodipine 5mg"], chronic_icds=["I10"])
    assert not any(is_stop_marker(o) for o in _orders(patient, "subdural_hematoma"))


def test_the_held_home_warfarin_leaves_the_in_effect_list_after_its_washout(patient_factory) -> None:
    patient = patient_factory(current_meds=["Warfarin 3mg", "Amlodipine 5mg"], chronic_icds=["I48", "I10"])
    orders = _orders(patient, "subdural_hematoma")
    washout = load_medication_effect_washout_days()["warfarin"]

    def in_effect(day: int) -> list[str]:
        return [
            drug_key(m.drug_name)
            for m in medications_in_effect(patient.current_medications, orders, ADMISSION.date(), day)
        ]

    assert "warfarin" in in_effect(washout - 1)
    assert in_effect(washout) == ["amlodipine"]
