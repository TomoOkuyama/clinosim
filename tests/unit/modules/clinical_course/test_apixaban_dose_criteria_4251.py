"""Issue #4251: the apixaban dose of the label's counted criteria.

The US atrial fibrillation and stroke protocols wrote the apixaban dose as a
condition ("5mg PO BID (2.5mg BID if age>=80, weight<=60kg, or Cr>=1.5)") that
nothing evaluated, so the sentence itself was prescribed. The ELIQUIS label
(section 2.1, nonvalvular atrial fibrillation) gives 2.5 mg twice daily "in
patients with at least two of the following characteristics: age greater than
or equal to 80 years, body weight less than or equal to 60 kg, serum
creatinine greater than or equal to 1.5 mg/dL". ``dose_reductions`` now states
that rule (``at_least_of``) for the protocols of that indication, and
``reduced_dose`` evaluates it from the age at admission, the charted weight and
the latest serum creatinine resulted by the decision time.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from pydantic import ValidationError

from clinosim.modules.clinical_course.complication_actions import (
    CountedCriteria,
    DoseReduction,
    load_complication_action_rules,
    reduced_dose,
    with_reduced_dose,
)
from clinosim.types.encounter import OrderResult

pytestmark = pytest.mark.unit

ADMIT = datetime(2026, 6, 1, 9, 0)
AT = ADMIT + timedelta(days=3)
AF = "atrial_fibrillation_rvr"
BASE = "5mg PO BID"
REDUCED = "2.5mg PO BID"


def _creatinine(value: float, at: datetime) -> OrderResult:
    return OrderResult(result_datetime=at, performed_by="T", lab_name="Creatinine", value=value, unit="mg/dL", flag="")


def _dose(patient_factory, *, age: int = 70, weight: float = 70.0, creatinine: float | None = 1.0, **kwargs):
    patient = patient_factory(age=age, date_of_birth=date(ADMIT.year - age, 1, 1))
    results = [] if creatinine is None else [_creatinine(creatinine, ADMIT + timedelta(hours=1))]
    return reduced_dose(
        "apixaban",
        weight,
        [],
        protocol=kwargs.get("protocol", AF),
        patient=patient,
        admission_datetime=ADMIT,
        results=results,
        at=AT,
    )


def test_the_rule_is_the_label_rule_of_the_atrial_fibrillation_protocols() -> None:
    rule = load_complication_action_rules().dose_reductions["apixaban"]
    assert rule.protocols == ("atrial_fibrillation_rvr", "cerebral_infarction")
    assert rule.at_least_of == CountedCriteria(
        at_least=2, age_years_at_least=80, weight_kg_at_most=60.0, serum_creatinine_mg_dl_at_least=1.5
    )
    assert (rule.dose, rule.weight_kg_at_most, rule.interacting_drugs, rule.dose_text) == (REDUCED, None, (), {})


@pytest.mark.parametrize(
    ("age", "weight", "creatinine", "expected"),
    [
        (70, 70.0, 1.0, None),  # none of the three
        (84, 70.0, 1.0, None),  # age only
        (70, 55.0, 1.0, None),  # weight only
        (70, 70.0, 1.8, None),  # creatinine only
        (84, 55.0, 1.0, REDUCED),  # age and weight
        (84, 70.0, 1.8, REDUCED),  # age and creatinine
        (70, 55.0, 1.8, REDUCED),  # weight and creatinine
        (84, 55.0, 1.8, REDUCED),  # all three
    ],
)
def test_two_of_the_three_characteristics_give_2_5_mg(patient_factory, age, weight, creatinine, expected) -> None:
    assert _dose(patient_factory, age=age, weight=weight, creatinine=creatinine) == expected


@pytest.mark.parametrize(
    ("age", "weight", "creatinine", "expected"),
    [
        (80, 60.0, 1.0, REDUCED),  # exactly 80 years and exactly 60 kg
        (80, 70.0, 1.5, REDUCED),  # exactly 80 years and exactly 1.5 mg/dL
        (70, 60.0, 1.5, REDUCED),  # exactly 60 kg and exactly 1.5 mg/dL
        (79, 60.0, 1.5 - 0.01, None),  # 79 years, 60 kg, 1.49 mg/dL: one criterion
        (80, 60.1, 1.49, None),  # 80 years, 60.1 kg, 1.49 mg/dL: one criterion
    ],
)
def test_the_limits_are_inclusive(patient_factory, age, weight, creatinine, expected) -> None:
    assert _dose(patient_factory, age=age, weight=weight, creatinine=creatinine) == expected


def test_the_age_is_the_completed_years_at_admission(patient_factory) -> None:
    eightieth = date(ADMIT.year - 80, ADMIT.month, ADMIT.day)
    for born, expected in ((eightieth, REDUCED), (eightieth + timedelta(days=1), None)):
        patient = patient_factory(age=80, date_of_birth=born)
        got = reduced_dose(
            "apixaban", 55.0, [], protocol=AF, patient=patient, admission_datetime=ADMIT, results=[], at=AT
        )
        assert got == expected, born


def test_the_creatinine_is_the_latest_resulted_by_the_decision_time(patient_factory) -> None:
    patient = patient_factory(age=84, date_of_birth=date(ADMIT.year - 84, 1, 1))

    def dose(results, at=AT):
        return reduced_dose(
            "apixaban", 70.0, [], protocol=AF, patient=patient, admission_datetime=ADMIT, results=results, at=at
        )

    high_then_normal = [_creatinine(1.8, ADMIT + timedelta(hours=1)), _creatinine(1.1, AT - timedelta(hours=2))]
    assert dose(high_then_normal) is None
    normal_then_high_later = [_creatinine(1.1, ADMIT + timedelta(hours=1)), _creatinine(1.8, AT + timedelta(hours=1))]
    assert dose(normal_then_high_later) is None, "a result after the decision time is not read"
    assert dose(normal_then_high_later, at=None) == REDUCED, "without a decision time, the latest result"
    assert dose([]) is None, "no creatinine: the criterion is not met"


def test_no_reduction_outside_the_indication(patient_factory) -> None:
    """The label's reduction is for nonvalvular atrial fibrillation; the
    treatment of DVT and PE (10 mg twice daily for 7 days, then 5 mg) has no
    such reduction. A caller that names no protocol (the complication
    treatment of a venous thromboembolism) gets none either."""
    for protocol in ("pulmonary_embolism", "deep_vein_thrombosis", None):
        assert _dose(patient_factory, age=84, weight=55.0, creatinine=1.8, protocol=protocol) is None


def test_the_edoxaban_rule_is_unchanged() -> None:
    assert reduced_dose("edoxaban", 55.0, []) == "30mg PO daily"
    assert reduced_dose("edoxaban", 80.0, ["Verapamil"]) == "30mg PO daily"
    assert reduced_dose("edoxaban", 80.0, []) is None
    assert reduced_dose("edoxaban", 55.0, [], protocol="pulmonary_embolism") == "30mg PO daily"


def test_with_reduced_dose_passes_the_stay_to_the_rule(patient_factory) -> None:
    patient = patient_factory(age=84, date_of_birth=date(ADMIT.year - 84, 1, 1))
    entry = {"drug_id": "apixaban", "dose": BASE, "route": "PO"}
    reduced = with_reduced_dose(
        entry,
        lambda: 55.0,
        [],
        protocol="cerebral_infarction",
        patient=patient,
        admission_datetime=ADMIT,
        results=[],
        at=AT,
    )
    assert reduced == {"drug_id": "apixaban", "dose": REDUCED, "route": "PO"}
    assert with_reduced_dose(entry, lambda: 55.0, [], protocol="pulmonary_embolism", patient=patient) is entry


def test_the_counted_rule_is_validated() -> None:
    with pytest.raises(ValidationError, match="at_least"):
        CountedCriteria(at_least=3, age_years_at_least=80, weight_kg_at_most=60.0)
    with pytest.raises(ValidationError, match="two criteria"):
        CountedCriteria(at_least=1, age_years_at_least=80)
    with pytest.raises(ValidationError, match="no condition"):
        DoseReduction(dose=REDUCED)
    with pytest.raises(ValidationError, match="unknown disease protocol"):
        DoseReduction(dose=REDUCED, weight_kg_at_most=60.0, protocols=("atrial_fibrilation",))
    with pytest.raises(ValidationError):
        CountedCriteria(at_least=2, age_years_at_least=80, weight_kg_at_most=60.0, creatinine=1.5)  # type: ignore[call-arg]
