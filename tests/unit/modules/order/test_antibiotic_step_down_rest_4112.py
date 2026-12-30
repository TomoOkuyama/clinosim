"""Issue #4112: the step-down of sepsis, cellulitis and acute cholecystitis (acute appendicitis has none).

The criteria sets of ``reference_data/antibiotic_step_down.yaml`` for these infections are the
model's own conventions built on the guidelines read (the YAML quotes them); the tests pin their
values, the protocol paths and the infections that are deliberately left without a step-down.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pytest

from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.order.antibiotic_step_down import (
    load_antibiotic_step_down_rules,
    meets_criteria,
    step_down_courses,
    step_down_orders,
)
from clinosim.modules.order.engine import place_admission_orders
from clinosim.types.encounter import VitalSignRecord

pytestmark = pytest.mark.unit

_ADMIT = datetime(2026, 3, 2, 9, 30)
_DAY1 = datetime(2026, 3, 3)


def _vital(**kw) -> VitalSignRecord:
    base = {
        "temperature_celsius": 37.0,
        "heart_rate": 80,
        "respiratory_rate": 18,
        "systolic_bp": 120,
        "spo2": 96.0,
        "on_supplemental_oxygen": False,
        "consciousness_level": "A",
    }
    return VitalSignRecord(recorded_datetime=_DAY1 - timedelta(hours=3), **{**base, **kw})


def test_criteria_values_of_the_new_sets() -> None:
    rules = load_antibiotic_step_down_rules().criteria
    sep = rules["sepsis_clinical_stability"]
    assert sep == rules["cap_clinical_stability"], "sepsis: the labelled convention repeats the CAP Table 10 values"
    ssti = rules["ssti_no_systemic_signs"]
    assert (ssti.temperature_max_celsius, ssti.max_heart_rate, ssti.max_respiratory_rate) == (38.0, 90, 24)
    assert ssti.min_spo2 is None and not ssti.room_air
    bil = rules["biliary_oral_tolerance"]
    assert (bil.temperature_max_celsius, bil.max_heart_rate, bil.min_systolic_bp) == (37.8, 100, 90)
    assert bil.max_respiratory_rate is None and bil.min_spo2 is None


@pytest.mark.parametrize(
    ("key", "ok", "failing"),
    [
        ("ssti_no_systemic_signs", {"temperature_celsius": 38.0, "heart_rate": 90}, {"heart_rate": 91}),
        ("ssti_no_systemic_signs", {}, {"temperature_celsius": 38.1}),
        ("ssti_no_systemic_signs", {"spo2": 80.0}, {"respiratory_rate": 25}),
        ("biliary_oral_tolerance", {"heart_rate": 100, "spo2": 85.0}, {"heart_rate": 101}),
        ("biliary_oral_tolerance", {"temperature_celsius": 37.8}, {"temperature_celsius": 37.9}),
        ("sepsis_clinical_stability", {"temperature_celsius": 37.8}, {"on_supplemental_oxygen": True}),
        ("sepsis_clinical_stability", {}, {"systolic_bp": 85}),
    ],
)
def test_each_limit_of_the_new_sets(key: str, ok: dict, failing: dict) -> None:
    assert meets_criteria(key, [_vital(**ok)], _DAY1, oral_intake=True)
    assert not meets_criteria(key, [_vital(**failing)], _DAY1, oral_intake=True)
    assert not meets_criteria(key, [_vital(**ok)], _DAY1, oral_intake=False), "oral intake is required"


def _admission(disease: str, country: str, seed: int = 7):
    protocol = load_disease_protocol(disease).model_dump()
    orders = place_admission_orders(
        protocol,
        "P1",
        "E1",
        _ADMIT,
        country,
        np.random.default_rng(seed),
        ordered_by="DR1",
        patient_weight_kg=60.0,
    )
    return protocol, orders


@pytest.mark.parametrize(
    ("disease", "country", "iv", "oral"),
    [
        ("sepsis", "japan", "meropenem", "levofloxacin"),
        ("sepsis", "us", "piperacillin_tazobactam", "levofloxacin"),
        ("cellulitis", "japan", "cefazolin", "cephalexin"),
        ("cellulitis", "us", "cefazolin", "cephalexin"),
        ("acute_cholecystitis", "japan", "cefmetazole", "cefditoren_pivoxil"),
        ("acute_cholecystitis", "us", "ceftriaxone", "amoxicillin_clavulanate"),
    ],
)
def test_the_admission_iv_course_has_its_oral_step_down(disease: str, country: str, iv: str, oral: str) -> None:
    protocol, orders = _admission(disease, country)
    drugs = protocol["drugs"]
    courses, _ = step_down_courses(orders, drugs, country, "E1", _DAY1)
    ((course, entry),) = [(o, e) for o, e in courses if o.drug_id == iv]
    (po,) = step_down_orders(course, entry, drugs, country, _DAY1, encounter_id="E1", patient_id="P1", ordered_by="DR1")
    assert po.drug_id == oral and po.route == "PO" and po.prior_order_id == course.order_id
    assert po.first_dose_at_start and po.administration_start is not None


def test_cholecystitis_metronidazole_ends_with_the_ceftriaxone_step_down() -> None:
    protocol, orders = _admission("acute_cholecystitis", "us")
    _, companions = step_down_courses(orders, protocol["drugs"], "us", "E1", _DAY1)
    assert [o.drug_id for o in companions] == ["metronidazole"]


@pytest.mark.parametrize("seed", range(6))
def test_sepsis_vancomycin_is_not_ended_by_the_step_down(seed: int) -> None:
    """The oral levofloxacin does not cover MRSA: an added vancomycin runs on (documented in the YAML)."""
    protocol, orders = _admission("sepsis", "us", seed)
    courses, companions = step_down_courses(orders, protocol["drugs"], "us", "E1", _DAY1)
    assert [o.drug_id for o, _ in courses] == ["piperacillin_tazobactam"]
    assert companions == []


@pytest.mark.parametrize("country", ["japan", "us"])
def test_acute_appendicitis_has_no_in_hospital_step_down(country: str) -> None:
    """The WSES 2020 text read states no adult IV-to-oral criterion (the oral switch is at discharge):
    no appendicitis entry names criteria."""
    drugs = load_disease_protocol("acute_appendicitis").model_dump()["drugs"]
    entries = drugs["first_line"][country]
    assert not [e for e in entries if e.get("step_down_criteria") or e.get("stop_with_step_down")]
    protocol, orders = _admission("acute_appendicitis", country)
    assert step_down_courses(orders, protocol["drugs"], country, "E1", _DAY1) == ([], [])
