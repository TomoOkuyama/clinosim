"""A protocol's discharge hold applies to the home medications (Issue #4221).

A disease protocol's ``medication_holds`` entry with ``applies_at_discharge``
holds its drugs on the discharge prescription whatever the source of the item:
the protocol's own discharge entries and the patient's home medications. After
an intracerebral hemorrhage a home anticoagulant or antiplatelet is not
continued at discharge (the 2022 AHA/ASA guideline places a resumption of
anticoagulation for atrial fibrillation about 7 to 8 weeks after the
hemorrhage); after an acute kidney injury the protocol's metformin, NSAID,
ACE inhibitor and ARB holds apply at discharge also when the final creatinine
no longer meets the AKI definition. Each held drug is logged with the
protocol's hold reason.
"""

from __future__ import annotations

from datetime import datetime

import numpy as np
import pytest

from clinosim import fired_counters
from clinosim.codes.drugs import drug_key
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.simulator.discharge_rx import (
    _discharge_protocol_hold_reason_en,
    _discharge_protocol_hold_reason_ja,
    build_discharge_rx,
)

pytestmark = pytest.mark.unit

ADMISSION = datetime(2026, 1, 1, 10, 30)
DISCHARGE = datetime(2026, 1, 12, 13, 30)


def _build(patient, disease_id: str, country_key: str, seed: int = 0) -> tuple[set[str], int]:
    """The drug keys of the prescription and the ``discharge.hold.protocol`` count."""
    fired_counters.reset()
    try:
        rx = build_discharge_rx(
            patient,
            disease_id,
            load_disease_protocol(disease_id),
            "PR-1",
            ADMISSION,
            np.random.default_rng(seed),
            country_key=country_key,
            final_renal_function=1.0,
            aki_active=False,
            discharge_datetime=DISCHARGE,
        )
        fired = fired_counters.snapshot().get("discharge.hold.protocol", 0)
    finally:
        fired_counters.reset()
    return {drug_key(it["drug_name"]) for it in rx.items}, fired


def _holds(patient) -> dict[str, tuple[str, str, str]]:
    return {
        drug_key(e.candidate_drug): (e.active_conflict, e.active_conflict_ja, e.timestamp)
        for e in patient.safety_skip_log
        if e.event_type == "hold"
    }


@pytest.mark.parametrize("country", ["us", "jp"])
@pytest.mark.parametrize("home_drugs", [["Apixaban", "Amlodipine"], ["Warfarin", "Aspirin", "Amlodipine"]])
def test_intracerebral_hemorrhage_holds_home_antithrombotics(patient_factory, country, home_drugs) -> None:
    patient = patient_factory(current_meds=home_drugs, chronic_icds=["I48.91", "I25.10"])
    prescribed, fired = _build(patient, "hemorrhagic_stroke", country)
    held = {drug_key(d) for d in home_drugs} - {"amlodipine"}
    assert not held & prescribed, "a home antithrombotic is not continued after an intracerebral hemorrhage"
    assert "amlodipine" in prescribed, "a drug no hold names is continued"
    reason = (
        _discharge_protocol_hold_reason_en("hemorrhagic_stroke"),
        _discharge_protocol_hold_reason_ja("hemorrhagic_stroke"),
        DISCHARGE.isoformat(),
    )
    logged = _holds(patient)
    assert {k: logged.get(k) for k in held} == {k: reason for k in held}
    assert fired == len(held)


@pytest.mark.parametrize("country", ["us", "jp"])
def test_aki_protocol_holds_home_drugs_after_renal_recovery(patient_factory, country) -> None:
    home = ["Candesartan", "Metformin", "Lisinopril", "Ibuprofen", "Amlodipine"]
    patient = patient_factory(current_meds=home, chronic_icds=["I10", "E11.9"])
    prescribed, fired = _build(patient, "acute_kidney_injury", country)
    held = {"candesartan", "metformin", "lisinopril", "ibuprofen"}
    assert not held & prescribed, "the AKI protocol's discharge holds apply to the home medications"
    assert "amlodipine" in prescribed
    reason = (
        _discharge_protocol_hold_reason_en("acute_kidney_injury"),
        _discharge_protocol_hold_reason_ja("acute_kidney_injury"),
        DISCHARGE.isoformat(),
    )
    logged = _holds(patient)
    assert {k: logged.get(k) for k in held} == {k: reason for k in held}
    assert fired >= len(held)


def test_a_hold_of_an_admission_only_protocol_does_not_reach_home_medications(patient_factory) -> None:
    """Heart failure's oral-to-IV diuretic hold is admission only: the home
    furosemide is continued."""
    patient = patient_factory(current_meds=["Furosemide"])
    prescribed, fired = _build(patient, "heart_failure_exacerbation", "us")
    assert "furosemide" in prescribed
    assert "furosemide" not in _holds(patient)
    assert fired == 0
