"""The discharge state carried into later encounters (Issue #4544).

A stay records the acute offsets the patient leaves with; the next encounter
starts from the chronic baseline plus those offsets decayed by the days since
the discharge; the carried size never exceeds what one stay added on its own,
so repeated readmissions do not stack offsets.
"""

from __future__ import annotations

import dataclasses
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim import determinism
from clinosim.modules.physiology.discharge_carry import (
    _load_carry_rules,
    carried_offsets,
    carry_discharge_state,
    discharge_state,
)
from clinosim.modules.physiology.engine import apply_state_delta, initialize_state
from clinosim.simulator import inpatient
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.patient import ChronicCondition, DischargeState, OutpatientVisitLedger, PatientPhysiologicalProfile

pytestmark = pytest.mark.unit

DISCHARGE = date(2024, 3, 1)


def _chronic(renal: float = 0.8) -> PhysiologicalState:
    profile = PatientPhysiologicalProfile(renal_reserve=renal)
    return initialize_state(profile, [], "P-4544")


def _renal_half_life() -> float:
    return _load_carry_rules()["renal_function"].half_life_days


def test_the_discharge_records_the_worsening_offsets_only() -> None:
    final = _chronic()
    apply_state_delta(final, "renal_function", -0.3)
    apply_state_delta(final, "anemia_level", 0.2)
    ds = discharge_state(final, {}, DISCHARGE)
    assert ds is not None
    assert ds.acute_offsets["renal_function"] == pytest.approx(-0.3)
    assert ds.acute_offsets["anemia_level"] == pytest.approx(0.2)
    assert "sodium_status" not in ds.acute_offsets  # at its baseline
    assert ds.own_offsets == ds.acute_offsets  # nothing was carried in


def test_a_state_without_a_baseline_records_nothing() -> None:
    assert discharge_state(PhysiologicalState(), {}, DISCHARGE) is None


def test_the_offset_decays_with_the_days_since_discharge() -> None:
    ds = DischargeState(DISCHARGE, {"renal_function": -0.3}, {"renal_function": -0.3})
    half = _renal_half_life()
    assert carried_offsets([ds], DISCHARGE)["renal_function"] == pytest.approx(-0.3)
    on_half = DISCHARGE + timedelta(days=round(half))
    assert carried_offsets([ds], on_half)["renal_function"] == pytest.approx(-0.3 * 0.5 ** (round(half) / half))
    week = carried_offsets([ds], DISCHARGE + timedelta(days=7))["renal_function"]
    month = carried_offsets([ds], DISCHARGE + timedelta(days=30))["renal_function"]
    assert -0.3 < week < month < 0.0
    window = _load_carry_rules()["renal_function"].window_days
    assert carried_offsets([ds], DISCHARGE + timedelta(days=window + 1)) == {}


def test_a_discharge_after_the_encounter_is_not_carried() -> None:
    ds = DischargeState(DISCHARGE, {"renal_function": -0.3}, {"renal_function": -0.3})
    assert carried_offsets([ds], DISCHARGE - timedelta(days=1)) == {}


def test_three_readmissions_in_a_row_do_not_stack_beyond_the_worst_single_stay() -> None:
    """Each stay adds the same −0.3 renal injury and is discharged without
    recovering; without the cap the carried offset would grow −0.3, −0.6, −0.9."""
    ledger = OutpatientVisitLedger()
    patient = SimpleNamespace(visit_ledger=ledger)
    day = DISCHARGE
    carried = []
    for _ in range(4):
        state = _chronic()
        carried_in = carry_discharge_state(state, patient, day)
        carried.append(carried_in.get("renal_function", 0.0))
        apply_state_delta(state, "renal_function", -0.3)  # the stay's own injury
        ds = discharge_state(state, carried_in, day + timedelta(days=5))
        assert ds is not None
        ledger.discharge_states.append(ds)
        day = day + timedelta(days=5)  # readmitted on the day of discharge
    assert carried[0] == 0.0
    assert all(c == pytest.approx(-0.3) for c in carried[1:]), carried


def test_the_encounter_starts_from_baseline_plus_the_carried_offset() -> None:
    ledger = OutpatientVisitLedger(
        discharge_states=[DischargeState(DISCHARGE, {"renal_function": -0.3}, {"renal_function": -0.3})]
    )
    patient = SimpleNamespace(visit_ledger=ledger)
    state = _chronic(0.8)
    carry_discharge_state(state, patient, datetime(2024, 3, 1, 10, 0))
    assert state.renal_baseline == pytest.approx(0.8)
    assert state.renal_function == pytest.approx(0.5)
    # the in-stay recovery of the carried offset stops at the baseline
    apply_state_delta(state, "renal_function", 0.5)
    assert state.renal_function == pytest.approx(0.8)


def test_a_patient_without_a_ledger_carries_nothing() -> None:
    state = _chronic(0.8)
    assert carry_discharge_state(state, SimpleNamespace(), DISCHARGE) == {}
    assert state.renal_function == pytest.approx(0.8)


def _admission(patient: object, when: datetime) -> PhysiologicalState:
    from tests.unit.simulator.test_inpatient_admission_phase_4204 import stay_inputs

    inputs = stay_inputs()
    inputs["patient"].visit_ledger = patient.visit_ledger  # type: ignore[attr-defined]
    inputs["event"] = dataclasses.replace(inputs["event"], event_date=when)
    _sev, _arch, state, _floor, _sec = inpatient._admission_state(
        inputs["patient"],
        inputs["event"],
        inputs["protocol"],
        determinism.default_rng(1),
        forced_severity="moderate",
        forced_archetype=None,
        secondary_protocol=None,
        country="US",
    )
    return state


def test_an_admission_carries_the_last_discharge_instead_of_fixed_floors() -> None:
    fresh = _admission(SimpleNamespace(visit_ledger=OutpatientVisitLedger()), datetime(2024, 3, 8))
    ledger = OutpatientVisitLedger(
        discharge_states=[DischargeState(DISCHARGE, {"renal_function": -0.2}, {"renal_function": -0.2})]
    )
    carried = _admission(SimpleNamespace(visit_ledger=ledger), datetime(2024, 3, 8))
    expected = -0.2 * 0.5 ** (7 / _renal_half_life())
    assert carried.renal_function - fresh.renal_function == pytest.approx(expected)
    assert carried.inflammation_level == pytest.approx(fresh.inflammation_level)


def test_chronic_condition_baseline_is_the_reference() -> None:
    """A CKD patient's carried offset is added to the CKD baseline, not to 1.0."""
    profile = PatientPhysiologicalProfile(renal_reserve=0.9)
    ckd = initialize_state(profile, [ChronicCondition(code="N18.4", severity_score=0.6)], "P-4544")
    ledger = OutpatientVisitLedger(
        discharge_states=[DischargeState(DISCHARGE, {"renal_function": -0.1}, {"renal_function": -0.1})]
    )
    base = ckd.renal_function
    assert base < 0.9  # the CKD coupling lowered the chronic value
    carry_discharge_state(ckd, SimpleNamespace(visit_ledger=ledger), DISCHARGE)
    assert ckd.renal_function == pytest.approx(base - 0.1)
    assert ckd.renal_baseline == pytest.approx(base)


def _write_back(person: object, final: PhysiologicalState, *, deceased: bool = False) -> None:
    from clinosim.simulator.helpers import _deactivate_to_layer1
    from clinosim.types.encounter import Encounter, EncounterType
    from clinosim.types.output import CIFPatientRecord
    from clinosim.types.patient import PatientProfile

    patient = PatientProfile(patient_id="P-4544")
    record = CIFPatientRecord(
        patient=patient,
        encounters=[
            Encounter(
                encounter_id="ENC-4544",
                patient_id="P-4544",
                encounter_type=EncounterType.INPATIENT,
                admission_datetime=datetime(2024, 2, 20, 9, 0),
                discharge_datetime=datetime(2024, 3, 1, 11, 0),
            )
        ],
        physiological_states=[final],
        deceased=deceased,
    )
    _deactivate_to_layer1(person, record, "bacterial_pneumonia", patient_cache={("P-4544", 2024): patient})


def _person() -> object:
    from clinosim.types.population import PersonRecord

    return PersonRecord(person_id="P-4544", household_id="H", age=70, sex="F", date_of_birth=date(1954, 1, 1))


def test_the_write_back_records_the_discharge_state_on_summary_and_ledger() -> None:
    person = _person()
    final = _chronic()
    apply_state_delta(final, "renal_function", -0.25)
    _write_back(person, final)
    summary = person.hospitalization_history[-1]  # type: ignore[attr-defined]
    assert summary.discharge_state is not None
    assert summary.discharge_state.discharge_date == DISCHARGE
    assert summary.discharge_state.acute_offsets["renal_function"] == pytest.approx(-0.25)
    assert person.visit_ledger.discharge_states == [summary.discharge_state]  # type: ignore[attr-defined]


def test_a_death_records_no_discharge_state() -> None:
    person = _person()
    final = _chronic()
    apply_state_delta(final, "renal_function", -0.25)
    _write_back(person, final, deceased=True)
    assert person.hospitalization_history[-1].discharge_state is None  # type: ignore[attr-defined]
    assert person.visit_ledger.discharge_states == []  # type: ignore[attr-defined]
