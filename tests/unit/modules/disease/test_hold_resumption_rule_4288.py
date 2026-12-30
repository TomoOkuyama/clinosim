"""The restart of a home oral anticoagulant held after a spontaneous
intracerebral hemorrhage (Issue #4288).

The hemorrhagic stroke protocol's anticoagulant discharge hold carries a
``resume`` block (2022 AHA/ASA guideline for spontaneous intracerebral
hemorrhage, section 9.1.3, recommendation 4: in atrial fibrillation,
"initiation of anticoagulation ≈7 to 8 weeks after ICH may be considered"):
the restart is due from 49 days after the hemorrhage (the day of admission)
for a patient with atrial fibrillation. ``resumption_due`` reads it. The
antiplatelet entry and the subdural hematoma holds have no such block and
are never due (the acute kidney injury holds restart on renal recovery, Issue
#4350, ``test_aki_hold_restart_rule_4350.py``). The block is validated at load
(``extra="forbid"``, an indication that is a patient condition group).
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from clinosim.modules.disease.discharge_holds import hold_resume_rule, is_resumption_due
from clinosim.modules.disease.protocol import load_all_disease_protocols, load_disease_protocol
from clinosim.modules.disease.protocol_blocks import MedicationHoldSpec
from clinosim.types.patient import ChronicCondition, HeldMedication, HomeMedication

pytestmark = pytest.mark.unit

ADMIT = date(2025, 8, 4)
DISCHARGE = date(2025, 8, 20)
AF = [ChronicCondition(code="I48.91", system="icd-10-cm")]


def _hold(drug: str = "Apixaban", reason: str = "hemorrhagic_stroke", **kw) -> HeldMedication:
    kw.setdefault("admission_date", ADMIT)
    return HeldMedication(
        medication=HomeMedication(drug_name=drug, dose="5mg", route="PO", frequency="bid"),
        hold_date=DISCHARGE,
        encounter_id="E1",
        reason=reason,
        **kw,
    )


def test_the_ich_anticoagulant_hold_resumes_after_49_days_with_atrial_fibrillation() -> None:
    protocol = load_disease_protocol("hemorrhagic_stroke")
    rule = hold_resume_rule(protocol, "Apixaban")
    assert rule is not None
    assert (rule.after_days, rule.indication) == (49, "atrial_fibrillation")
    for drug in ("Apixaban", "Rivaroxaban", "Dabigatran", "Edoxaban", "Warfarin"):
        assert hold_resume_rule(protocol, drug) == rule, drug


def test_no_resume_rule_for_antiplatelets_or_other_holding_protocols() -> None:
    assert hold_resume_rule(load_disease_protocol("hemorrhagic_stroke"), "Aspirin") is None
    assert hold_resume_rule(load_disease_protocol("hemorrhagic_stroke"), "Clopidogrel") is None
    assert hold_resume_rule(load_disease_protocol("subdural_hematoma"), "Apixaban") is None


def test_only_the_ich_anticoagulant_entry_declares_a_timed_resume_block() -> None:
    declared = {
        (disease_id, tuple(entry["drugs"]))
        for disease_id, protocol in load_all_disease_protocols().items()
        for entry in protocol.medication_holds
        if (entry.get("resume") or {}).get("after_days")
    }
    assert declared == {
        (
            "hemorrhagic_stroke",
            ("Apixaban", "Rivaroxaban", "Dabigatran", "Edoxaban", "Warfarin", "Heparin", "Enoxaparin"),
        )
    }


def test_due_from_day_49_after_the_hemorrhage() -> None:
    hold = _hold()
    assert not is_resumption_due(hold, ADMIT + timedelta(days=48), AF, creatinine=None)
    assert is_resumption_due(hold, ADMIT + timedelta(days=49), AF, creatinine=None)
    assert is_resumption_due(hold, ADMIT + timedelta(days=200), AF, creatinine=None)


def test_the_day_count_starts_at_the_discharge_when_the_admission_is_unknown() -> None:
    hold = _hold(admission_date=None)
    assert not is_resumption_due(hold, DISCHARGE + timedelta(days=48), AF, creatinine=None)
    assert is_resumption_due(hold, DISCHARGE + timedelta(days=49), AF, creatinine=None)


def test_not_due_without_atrial_fibrillation() -> None:
    later = ADMIT + timedelta(days=120)
    assert not is_resumption_due(_hold(), later, [ChronicCondition(code="I25.10", system="icd-10-cm")], creatinine=None)
    assert not is_resumption_due(_hold(), later, [], creatinine=None)
    assert is_resumption_due(_hold(), later, ["I48.0"], creatinine=None)


def test_never_due_for_an_ended_hold_an_antiplatelet_or_another_protocol() -> None:
    later = ADMIT + timedelta(days=120)
    assert not is_resumption_due(_hold(hold_end_date=ADMIT + timedelta(days=60)), later, AF, creatinine=None)
    assert not is_resumption_due(_hold("Aspirin"), later, AF, creatinine=None)
    assert not is_resumption_due(_hold(reason="subdural_hematoma"), later, AF, creatinine=None)
    assert not is_resumption_due(_hold("Metformin", reason="acute_kidney_injury"), later, AF, creatinine=None)
    assert not is_resumption_due(_hold(reason="no_such_disease"), later, AF, creatinine=None)


def test_the_resume_block_is_validated() -> None:
    entry = {"drugs": ["Apixaban"], "reason": "r", "applies_at_discharge": True}
    MedicationHoldSpec.model_validate({**entry, "resume": {"after_days": 49, "indication": "atrial_fibrillation"}})
    with pytest.raises(ValidationError):
        MedicationHoldSpec.model_validate(
            {**entry, "resume": {"after_days": 49, "indication": "atrial_fibrillation", "afterdays": 1}}
        )
    with pytest.raises(ValidationError):
        MedicationHoldSpec.model_validate({**entry, "resume": {"after_days": 0, "indication": "atrial_fibrillation"}})
    with pytest.raises(ValidationError):
        MedicationHoldSpec.model_validate({**entry, "resume": {"after_days": 49, "indication": "no_such_group"}})
    with pytest.raises(ValidationError):
        MedicationHoldSpec.model_validate(
            {**entry, "applies_at_discharge": False, "resume": {"after_days": 49, "indication": "atrial_fibrillation"}}
        )
    with pytest.raises(ValidationError):
        MedicationHoldSpec.model_validate({**entry, "drug": ["typo"]})
