"""Issue #4112: the admission IV antibiotic is stepped down to its oral drug in hospital.

``drugs.first_line`` entries of the pneumonia and urinary tract infection protocols name criteria
(``step_down_criteria``, ``reference_data/antibiotic_step_down.yaml``) and their oral drug
(``step_down``). When the patient meets the criteria on the readings of the day before, the oral
drug is ordered and first given at its first dose slot of the day, and the IV course ends then.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pytest

from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.order.antibiotic_step_down import (
    end_companion_course,
    end_iv_course,
    load_antibiotic_step_down_rules,
    meets_criteria,
    step_down_courses,
    step_down_orders,
)
from clinosim.modules.order.engine import place_admission_orders
from clinosim.modules.order.mar import generate_mar
from clinosim.types.encounter import VitalSignRecord
from clinosim.types.staff import StaffRoster

pytestmark = pytest.mark.unit

_ADMIT = datetime(2026, 3, 2, 9, 30)
_DAY1 = datetime(2026, 3, 3)


def _vital(at: datetime, **kw) -> VitalSignRecord:
    base = {
        "temperature_celsius": 37.0,
        "heart_rate": 80,
        "respiratory_rate": 18,
        "systolic_bp": 120,
        "spo2": 96.0,
        "on_supplemental_oxygen": False,
        "consciousness_level": "A",
    }
    return VitalSignRecord(recorded_datetime=at, **{**base, **kw})


def _stable(at: datetime = _DAY1 - timedelta(hours=6)) -> list[VitalSignRecord]:
    return [_vital(at)]


def test_table_10_values_of_the_cap_guideline() -> None:
    c = load_antibiotic_step_down_rules().criteria["cap_clinical_stability"]
    assert (c.temperature_max_celsius, c.max_heart_rate, c.max_respiratory_rate) == (37.8, 100, 24)
    assert (c.min_systolic_bp, c.min_spo2, c.room_air) == (90, 90.0, True)


@pytest.mark.parametrize(
    "kw",
    [
        {"temperature_celsius": 37.9},
        {"heart_rate": 101},
        {"respiratory_rate": 25},
        {"systolic_bp": 89},
        {"spo2": 89.0},
        {"on_supplemental_oxygen": True},
        {"consciousness_level": "V"},
    ],
)
def test_one_failed_criterion_keeps_the_iv_course(kw: dict) -> None:
    """Each criterion of Table 10 on its own keeps the patient on the IV course."""
    vitals = [*_stable(_DAY1 - timedelta(hours=10)), _vital(_DAY1 - timedelta(hours=2), **kw)]
    assert not meets_criteria("cap_clinical_stability", vitals, _DAY1, oral_intake=True)


def test_stable_patient_with_oral_intake_meets_the_criteria() -> None:
    assert meets_criteria("cap_clinical_stability", _stable(), _DAY1, oral_intake=True)


def test_no_oral_intake_or_no_recent_reading_keeps_the_iv_course() -> None:
    assert not meets_criteria("cap_clinical_stability", _stable(), _DAY1, oral_intake=False)
    assert not meets_criteria("cap_clinical_stability", [], _DAY1, oral_intake=True)
    assert not meets_criteria("cap_clinical_stability", _stable(_DAY1 - timedelta(hours=30)), _DAY1, oral_intake=True)


def test_cuti_criteria_do_not_read_oxygen_or_respiratory_rate() -> None:
    v = _vital(_DAY1 - timedelta(hours=3), spo2=85.0, respiratory_rate=30, on_supplemental_oxygen=True)
    assert meets_criteria("cuti_clinical_improvement", [v], _DAY1, oral_intake=True)
    assert not meets_criteria("cap_clinical_stability", [v], _DAY1, oral_intake=True)


def _admission(disease: str, country: str):
    return load_disease_protocol(disease).model_dump(), place_admission_orders(
        load_disease_protocol(disease).model_dump(),
        "P1",
        "E1",
        _ADMIT,
        country,
        np.random.default_rng(7),
        ordered_by="DR1",
        patient_weight_kg=60.0,
    )


@pytest.mark.parametrize(
    ("disease", "country", "iv", "oral"),
    [
        ("bacterial_pneumonia", "us", "ceftriaxone", "amoxicillin_clavulanate"),
        ("bacterial_pneumonia", "japan", "ampicillin_sulbactam", "amoxicillin"),
        ("aspiration_pneumonia", "us", "ampicillin_sulbactam", "amoxicillin_clavulanate"),
        ("aspiration_pneumonia", "japan", "ampicillin_sulbactam", "amoxicillin_clavulanate"),
        ("urinary_tract_infection", "us", "ciprofloxacin", "ciprofloxacin"),
        ("urinary_tract_infection", "japan", "ceftriaxone", "levofloxacin"),
    ],
)
def test_iv_course_ends_when_the_oral_drug_is_first_given(
    disease: str, country: str, iv: str, oral: str, patient_factory
) -> None:
    protocol, orders = _admission(disease, country)
    drugs = protocol["drugs"]
    assert not [o for o in orders if o.drug_id == oral and o.route == "PO"], (
        "no oral antibiotic is ordered at admission"
    )
    courses, companions = step_down_courses(orders, drugs, country, "E1", _DAY1)
    ((course, entry),) = [(o, e) for o, e in courses if o.drug_id == iv]
    new = step_down_orders(course, entry, drugs, country, _DAY1, encounter_id="E1", patient_id="P1", ordered_by="DR1")
    (po,) = new
    assert po.drug_id == oral and po.route == "PO" and po.prior_order_id == course.order_id
    assert po.order_id == f"{course.order_id}-STEPDOWN" and po.first_dose_at_start
    assert po.administration_start is not None and po.administration_start.date() == _DAY1.date()
    end_iv_course(course, po)
    for companion in companions:
        end_companion_course(companion, po.administration_start)
    orders.extend(new)
    patient = patient_factory(patient_id="P1", age=60, sex="M")
    given = []
    for day in range(0, 4):
        for m in generate_mar(patient, orders, day, _ADMIT, roster=StaffRoster(), rng=np.random.default_rng(day)):
            if m.status == "given" and m.drug_id in (iv, oral, "azithromycin", "ciprofloxacin", "ceftriaxone"):
                given.append(m)
    ivs = [m for m in given if m.route == "IV"]
    pos = [m for m in given if m.route == "PO"]
    assert pos and ivs
    first_po = min(m.scheduled_datetime for m in pos)
    last_iv = max(m.scheduled_datetime for m in ivs)
    assert first_po == po.administration_start
    assert last_iv < first_po, "no IV dose of the course after the oral drug starts"
    assert first_po - last_iv <= timedelta(hours=24), "no gap longer than one dosing interval"


def test_companion_antibiotic_ends_with_the_course() -> None:
    protocol, orders = _admission("bacterial_pneumonia", "us")
    courses, companions = step_down_courses(orders, protocol["drugs"], "us", "E1", _DAY1)
    assert [o.drug_id for o in companions] == ["azithromycin"]
    assert [o.drug_id for o, _ in courses] == ["ceftriaxone"]


def test_a_stepped_down_course_is_not_offered_again() -> None:
    protocol, orders = _admission("bacterial_pneumonia", "us")
    ((course, entry),) = step_down_courses(orders, protocol["drugs"], "us", "E1", _DAY1)[0]
    orders.extend(
        step_down_orders(
            course, entry, protocol["drugs"], "us", _DAY1, encounter_id="E1", patient_id="P1", ordered_by="DR1"
        )
    )
    assert step_down_courses(orders, protocol["drugs"], "us", "E1", _DAY1) == (
        [],
        [orders[[o.drug_id for o in orders].index("azithromycin")]],
    )


def test_a_course_replaced_by_an_escalation_is_not_stepped_down() -> None:
    """An antibiotic a class switch (the escalation) has replaced is not stepped down: the oral drug
    would follow a course that no longer runs."""
    from dataclasses import replace

    protocol, orders = _admission("bacterial_pneumonia", "us")
    ((course, _),) = step_down_courses(orders, protocol["drugs"], "us", "E1", _DAY1)[0]
    escalation = replace(
        course,
        order_id="ORD-E1-ESC-D3-Meropene",
        drug_id="meropenem",
        display_name="Meropenem 1g IV q8h",
        ordered_datetime=_DAY1 - timedelta(hours=12),
    )
    assert step_down_courses([*orders, escalation], protocol["drugs"], "us", "E1", _DAY1)[0] == []


_ORAL_ANTIBIOTICS = {"ciprofloxacin", "trimethoprim_sulfamethoxazole"}


@pytest.mark.parametrize("seed", range(12))
@pytest.mark.parametrize(("left", "expected"), [(4, [("ciprofloxacin", 4)]), (0, [])])
def test_the_oral_drug_begun_in_hospital_is_the_one_of_its_class_on_the_prescription(
    seed: int, left: int, expected: list, patient_factory
) -> None:
    """The urinary tract infection prescription draws one oral antibiotic of its exclusive class; a
    drug begun in hospital is that one whatever the draw, for the days it has left, none once its
    course ended in hospital (no other agent of the class takes its place)."""
    from clinosim.simulator.discharge_rx import build_discharge_rx

    rx = build_discharge_rx(
        patient_factory(patient_id="P1", age=60, sex="F"),
        "urinary_tract_infection",
        load_disease_protocol("urinary_tract_infection"),
        "DR1",
        _ADMIT,
        np.random.default_rng(seed),
        encounter_id="E1",
        country_key="us",
        course_days_left={"ciprofloxacin": left},
    )
    oral = [(i["drug_id"], i["duration_days"]) for i in (rx.items if rx else []) if i["drug_id"] in _ORAL_ANTIBIOTICS]
    assert oral == expected
