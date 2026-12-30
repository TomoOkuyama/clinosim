"""The restart of a home medication held for acute kidney injury once the
creatinine recheck shows recovery (Issue #4350).

The acute kidney injury protocol holds metformin, ACE inhibitors, ARBs and
NSAIDs at discharge; the AKI course of any stay (``aki_response.yaml``) holds
nephrotoxic or renally cleared drugs while the final creatinine meets the AKI
definition. No rule restarted them. KDIGO 2012 (Kidney Int Suppl 2012;2:1-138)
gives no restart criterion for these drugs, so the rule is a clinosim
modelling choice: a held drug restarts at a visit whose creatinine no longer
meets the guideline's AKI definition against the stay's baseline
(recommendation 2.1.1: "Increase in SCr to >=1.5 times baseline"), the
``resume`` vocabulary's ``when: renal_recovered``. NSAIDs stay stopped
(``when: never``).
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from clinosim.modules.disease.discharge_holds import hold_resume_rule, is_resumption_due, resume_rule
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.disease.protocol_blocks import MedicationHoldSpec
from clinosim.modules.renal.aki_response import aki_hold_resume_when, is_renal_recovered, stay_baseline_creatinine
from clinosim.types.encounter import OrderResult
from clinosim.types.patient import (
    AKI_HOLD_REASON,
    RESUME_WHEN_NEVER,
    RESUME_WHEN_RENAL_RECOVERED,
    HeldMedication,
    HomeMedication,
)

pytestmark = pytest.mark.unit

ADMIT = date(2025, 1, 10)
DISCHARGE = date(2025, 1, 17)
VISIT = DISCHARGE + timedelta(days=14)


def _hold(drug: str, reason: str = "acute_kidney_injury", baseline: float | None = 1.0, **kw) -> HeldMedication:
    return HeldMedication(
        medication=HomeMedication(drug_name=drug, dose="500mg", route="PO", frequency="bid"),
        hold_date=DISCHARGE,
        admission_date=ADMIT,
        encounter_id="E1",
        reason=reason,
        baseline_creatinine=baseline,
        **kw,
    )


@pytest.mark.parametrize("drug", ["Metformin", "Enalapril", "Lisinopril", "Candesartan", "Losartan", "Azilsartan"])
def test_the_aki_protocol_restarts_metformin_acei_and_arb_on_renal_recovery(drug: str) -> None:
    rule = hold_resume_rule(load_disease_protocol("acute_kidney_injury"), drug)
    assert rule is not None
    assert (rule.when, rule.after_days, rule.indication) == (RESUME_WHEN_RENAL_RECOVERED, None, None)


@pytest.mark.parametrize("drug", ["Ibuprofen", "Celecoxib", "Loxoprofen", "Diclofenac"])
def test_the_aki_protocol_keeps_nsaids_stopped(drug: str) -> None:
    rule = hold_resume_rule(load_disease_protocol("acute_kidney_injury"), drug)
    assert rule is not None and rule.when == RESUME_WHEN_NEVER


def test_the_aki_course_hold_restarts_on_recovery_except_nsaids() -> None:
    assert aki_hold_resume_when("hydrochlorothiazide") == RESUME_WHEN_RENAL_RECOVERED
    assert aki_hold_resume_when("Spironolactone") == RESUME_WHEN_RENAL_RECOVERED
    assert aki_hold_resume_when("Metformin") == RESUME_WHEN_RENAL_RECOVERED
    assert aki_hold_resume_when("Candesartan") == RESUME_WHEN_RENAL_RECOVERED
    assert aki_hold_resume_when("Ibuprofen") == RESUME_WHEN_NEVER
    assert aki_hold_resume_when("Celecoxib") == RESUME_WHEN_NEVER
    assert resume_rule(_hold("Hydrochlorothiazide", reason=AKI_HOLD_REASON)).when == RESUME_WHEN_RENAL_RECOVERED
    assert resume_rule(_hold("Ibuprofen", reason=AKI_HOLD_REASON)).when == RESUME_WHEN_NEVER


def test_the_rule_of_a_protocol_hold_is_the_protocol_entry() -> None:
    assert resume_rule(_hold("Metformin")) == hold_resume_rule(
        load_disease_protocol("acute_kidney_injury"), "Metformin"
    )
    assert resume_rule(_hold("Aspirin", reason="hemorrhagic_stroke")) is None
    assert resume_rule(_hold("Metformin", reason="no_such_reason")) is None


def test_recovered_when_the_creatinine_is_below_the_ratio_of_the_baseline() -> None:
    # KDIGO 2.1.1: AKI is a creatinine of at least 1.5 times baseline.
    assert is_renal_recovered(1.49, 1.0)
    assert not is_renal_recovered(1.5, 1.0)
    assert not is_renal_recovered(2.4, 1.0)


def test_the_baseline_is_the_lowest_creatinine_of_the_stay() -> None:
    from datetime import datetime

    def cr(day: int, value: float, lab: str = "Creatinine") -> OrderResult:
        return OrderResult(result_datetime=datetime(2025, 1, day, 6), lab_name=lab, value=value)

    assert stay_baseline_creatinine([cr(10, 2.8), cr(12, 1.9), cr(15, 1.3), cr(16, 0.4, "K")]) == 1.3
    assert stay_baseline_creatinine([cr(10, 4.0, "K")]) is None


def test_due_at_a_visit_whose_creatinine_no_longer_meets_the_aki_definition() -> None:
    hold = _hold("Metformin")
    assert is_resumption_due(hold, VISIT, [], creatinine=1.2)
    assert not is_resumption_due(hold, VISIT, [], creatinine=1.6)
    assert not is_resumption_due(hold, VISIT, [], creatinine=None)


def test_not_due_without_a_baseline_an_nsaid_or_an_ended_hold() -> None:
    assert not is_resumption_due(_hold("Metformin", baseline=None), VISIT, [], creatinine=0.9)
    assert not is_resumption_due(_hold("Ibuprofen"), VISIT, [], creatinine=0.9)
    assert not is_resumption_due(_hold("Ibuprofen", reason=AKI_HOLD_REASON), VISIT, [], creatinine=0.9)
    assert not is_resumption_due(_hold("Metformin", hold_end_date=VISIT), VISIT, [], creatinine=0.9)
    assert is_resumption_due(_hold("Hydrochlorothiazide", reason=AKI_HOLD_REASON), VISIT, [], creatinine=0.9)


def test_the_ich_rule_ignores_the_creatinine() -> None:
    hold = _hold("Apixaban", reason="hemorrhagic_stroke", baseline=None)
    af = ["I48.0"]
    assert not is_resumption_due(hold, ADMIT + timedelta(days=48), af, creatinine=0.9)
    assert is_resumption_due(hold, ADMIT + timedelta(days=49), af, creatinine=None)


def test_the_when_rule_is_validated() -> None:
    entry = {"drugs": ["Metformin"], "reason": "r", "applies_at_discharge": True}
    MedicationHoldSpec.model_validate({**entry, "resume": {"when": "renal_recovered"}})
    MedicationHoldSpec.model_validate({**entry, "resume": {"when": "never"}})
    for bad in (
        {"when": "recovered"},
        {"when": "renal_recovered", "after_days": 49},
        {"when": "never", "indication": "atrial_fibrillation"},
        {"after_days": 49},
        {},
    ):
        with pytest.raises(ValidationError):
            MedicationHoldSpec.model_validate({**entry, "resume": bad})
