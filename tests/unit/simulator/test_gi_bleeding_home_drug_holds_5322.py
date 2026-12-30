"""A gastrointestinal bleed holds the home anticoagulant and stops the home NSAID (Issue #5322).

The protocol's ``medication_holds`` cover every oral anticoagulant and every
NSAID of the drug catalog except aspirin. The anticoagulant is held during the
stay and prescribed again at discharge; the NSAID stays off the discharge
prescription. Aspirin (secondary prevention) is not held.
"""

from __future__ import annotations

from datetime import datetime

import numpy as np
import pytest

from clinosim.codes.drugs import all_drug_ids, drug_classes, drug_key
from clinosim.locale.loaders.medical_display import hold_reason_display
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.order.stop_marker import is_stop_marker
from clinosim.simulator.discharge_rx import build_discharge_rx
from clinosim.simulator.medication_pipeline import _generate_home_medication_orders

pytestmark = pytest.mark.unit

DISEASE = "gi_bleeding"
ADMISSION = datetime(2026, 1, 1, 8, 0)
DISCHARGE = datetime(2026, 1, 8, 13, 30)

ANTICOAGULANTS = {d for d in all_drug_ids() if {"anticoagulant.vka", "anticoagulant.doac"} & set(drug_classes(d))}
NSAIDS = {d for d in all_drug_ids() if "nsaid" in drug_classes(d) and "antiplatelet" not in drug_classes(d)}


def _held() -> dict[str, dict]:
    return {drug_key(d): h for h in load_disease_protocol(DISEASE).medication_holds for d in h["drugs"]}


def test_the_holds_cover_the_catalog_classes_and_nothing_else() -> None:
    held = _held()
    assert {"warfarin", "apixaban"} <= ANTICOAGULANTS and {"celecoxib", "loxoprofen"} <= NSAIDS
    assert set(held) == ANTICOAGULANTS | NSAIDS
    assert {d for d, h in held.items() if h.get("applies_at_discharge")} == NSAIDS


def test_every_hold_reason_has_a_japanese_display() -> None:
    for hold in load_disease_protocol(DISEASE).medication_holds:
        ja = hold_reason_display(hold["reason"], "ja")
        assert ja and ja != hold["reason"] and ja != hold_reason_display(hold["reason"], "en")


@pytest.mark.parametrize("country", ["us", "jp"])
@pytest.mark.parametrize(
    ("home_med", "in_stay", "at_discharge"),
    [
        ("Apixaban 5mg", False, True),
        ("Warfarin 3mg", False, True),
        ("Celecoxib 200mg", False, False),
        ("Loxoprofen 60mg", False, False),
        ("Aspirin 100mg", True, True),
    ],
)
def test_home_drug_in_the_stay_and_at_discharge(
    patient_factory, home_med: str, in_stay: bool, at_discharge: bool, country: str
) -> None:
    protocol = load_disease_protocol(DISEASE)
    patient = patient_factory(current_meds=[home_med, "Amlodipine 5mg"], chronic_icds=["I48", "I25", "M17", "I10"])
    drug = drug_key(home_med.split()[0])
    orders, _ = _generate_home_medication_orders(
        patient,
        encounter_id="ENC-1",
        admission_datetime=ADMISSION,
        attending_id="PR-1",
        rng=np.random.default_rng(0),
        disease_id=DISEASE,
        protocol=protocol,
        country_key=country,
    )
    ordered = {drug_key(o.display_name) for o in orders if not is_stop_marker(o)}
    assert "amlodipine" in ordered
    assert (drug in ordered) is in_stay
    logged = {drug_key(e.candidate_drug) for e in patient.safety_skip_log if e.event_type == "hold"}
    assert logged == (set() if in_stay else {drug})
    rx = build_discharge_rx(
        patient,
        DISEASE,
        protocol,
        "PR-1",
        ADMISSION,
        np.random.default_rng(0),
        country_key=country,
        final_renal_function=1.0,
        discharge_datetime=DISCHARGE,
    )
    assert (drug in {drug_key(i["drug_name"]) for i in rx.items}) is at_discharge
