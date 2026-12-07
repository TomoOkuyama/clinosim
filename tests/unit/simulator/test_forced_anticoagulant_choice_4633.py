"""The forced-scenario knob ``patient.anticoagulant_choice`` (Issue #4633).

The stroke plan's anticoagulant is a hash choice (DOAC 0.8 / warfarin 0.2), so a corpus scenario of the warfarin
paths reached it only by luck of the random stream. The knob names the ``drug_id`` the stay uses and removes any home
anticoagulant; it is absent (``None``) in every other run, where the hash choice is unchanged.
"""

from __future__ import annotations

import pytest

from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.simulator.antithrombotic_plan import chosen_anticoagulant, without_home_anticoagulants
from clinosim.simulator.engine import _apply_anticoagulant_choice_override
from clinosim.types.patient import HomeMedication, PatientProfile

pytestmark = pytest.mark.unit

ENCOUNTERS = [f"ENC-P-{n:012d}" for n in range(60)]


@pytest.mark.parametrize("country", ["us", "japan"])
def test_the_knob_picks_the_named_entry_for_every_encounter(country: str) -> None:
    protocol = load_disease_protocol("cerebral_infarction")
    plan = protocol.antithrombotic_plan
    assert plan is not None
    hashed = {chosen_anticoagulant(protocol, plan, country, "P", e)["drug_id"] for e in ENCOUNTERS}  # type: ignore[index]
    assert hashed > {"warfarin"}  # the hash alone also picks another agent, so the knob matters
    forced = {chosen_anticoagulant(protocol, plan, country, "P", e, "warfarin")["drug_id"] for e in ENCOUNTERS}  # type: ignore[index]
    assert forced == {"warfarin"}


def test_a_drug_the_block_does_not_have_raises() -> None:
    protocol = load_disease_protocol("cerebral_infarction")
    plan = protocol.antithrombotic_plan
    assert plan is not None
    with pytest.raises(ValueError, match="anticoagulant_choice"):
        chosen_anticoagulant(protocol, plan, "us", "P", "ENC-P-1", "no_such_drug")


def test_the_override_sets_the_choice_and_drops_home_anticoagulants_only() -> None:
    warfarin = HomeMedication(drug_name="Warfarin", dose="2 mg", frequency="daily")
    statin = HomeMedication(drug_name="Atorvastatin", dose="20 mg", frequency="daily")
    patient = PatientProfile(patient_id="P", age=74, sex="M")
    assert patient.anticoagulant_choice is None
    patient.current_medications = [warfarin, statin]
    patient.baseline_chronic_medications = [warfarin, statin]
    _apply_anticoagulant_choice_override(patient, None)
    assert patient.anticoagulant_choice is None and len(patient.current_medications) == 2
    _apply_anticoagulant_choice_override(patient, "warfarin")
    assert patient.anticoagulant_choice == "warfarin"
    assert [m.drug_name for m in patient.current_medications] == ["Atorvastatin"]
    assert [m.drug_name for m in patient.baseline_chronic_medications] == ["Atorvastatin"]
    assert without_home_anticoagulants([statin]) == [statin]


def test_the_knob_is_not_written_to_the_cif() -> None:
    from clinosim.modules.output.cif_writer import cif_record_dict
    from clinosim.types.output import CIFPatientRecord

    patient = PatientProfile(patient_id="P", age=74, sex="M", anticoagulant_choice="warfarin")
    record = CIFPatientRecord(patient=patient)
    assert "anticoagulant_choice" not in cif_record_dict(record)["patient"]
