"""Issue #4718: the antibiotic course of an operated appendicitis or cholecystitis stay follows the source control.

The days after the operation are the model's convention inside the guideline range (the YAML quotes
WSES 2020 and Tokyo Guidelines 2018); the tests pin the mapping of severity to the course, the
effect on the orders (end at the operation, the stated course, the step-down) and the discharge
prescription.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pytest

from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.order.antibiotic_step_down import step_down_courses, step_down_orders
from clinosim.modules.order.engine import place_admission_orders
from clinosim.modules.order.source_control_course import (
    apply_source_control_courses,
    cap_step_down_course,
    escalation_course_days,
    source_control_days_left,
)
from clinosim.types.encounter import MedicationAdministration

pytestmark = pytest.mark.unit

_ADMIT = datetime(2026, 3, 2, 9, 30)
_OPERATION_END = datetime(2026, 3, 3, 14, 0)
_COUNTRIES = ("japan", "us")
_DISEASES = ("acute_appendicitis", "acute_cholecystitis")


def _admission(disease: str, country: str):
    protocol = load_disease_protocol(disease).model_dump()
    orders = place_admission_orders(
        protocol, "P1", "E1", _ADMIT, country, np.random.default_rng(7), ordered_by="DR1", patient_weight_kg=60.0
    )
    return protocol["drugs"], orders


def _antibiotic_entries(drugs: dict, country: str) -> list[dict]:
    return [e for e in drugs["first_line"][country] if e.get("course_after_source_control_days")]


@pytest.mark.parametrize("disease", _DISEASES)
@pytest.mark.parametrize("country", _COUNTRIES)
def test_every_admission_antibiotic_states_the_same_course_by_severity(disease: str, country: str) -> None:
    drugs, _ = _admission(disease, country)
    entries = _antibiotic_entries(drugs, country)
    assert entries, "the course is stated on the admission antibiotics"
    for entry in entries:
        assert entry["course_after_source_control_days"] == {"mild": 0, "moderate": 0, "severe": 4}
    # The oral drugs of the discharge prescription are the complicated stay's.
    oral = [e for e in drugs["discharge_oral"][country] if e.get("source_control_course")]
    assert oral and all(e["only_if_severity"] == ["severe"] for e in oral)


@pytest.mark.parametrize("disease", _DISEASES)
@pytest.mark.parametrize("country", _COUNTRIES)
def test_the_uncomplicated_stay_ends_its_course_at_the_operation_and_has_no_step_down(
    disease: str, country: str
) -> None:
    drugs, orders = _admission(disease, country)
    apply_source_control_courses(orders, drugs, country, "E1", "moderate", _OPERATION_END, _ADMIT)
    ended = [o for o in orders if o.administration_end == _OPERATION_END]
    assert {o.drug_id for o in ended} == {e["drug_id"] for e in _antibiotic_entries(drugs, country)}
    assert step_down_courses(orders, drugs, country, "E1", datetime(2026, 3, 3)) == ([], [])


@pytest.mark.parametrize("country", _COUNTRIES)
def test_the_complicated_appendicitis_stay_states_four_days_after_the_operation(country: str) -> None:
    drugs, orders = _admission("acute_appendicitis", country)
    apply_source_control_courses(orders, drugs, country, "E1", "severe", _OPERATION_END, _ADMIT)
    for entry in _antibiotic_entries(drugs, country):
        (order,) = [o for o in orders if o.drug_id == entry["drug_id"]]
        # Given from the admission day to the day before the course ends: 2026-03-07 is operation + 4 days.
        assert order.administration_end is None
        assert (
            order.duration_days == (_OPERATION_END + timedelta(days=4)).date().toordinal() - _ADMIT.date().toordinal()
        )


@pytest.mark.parametrize("country", _COUNTRIES)
def test_the_complicated_cholecystitis_stay_keeps_its_step_down_for_the_days_left(country: str) -> None:
    drugs, orders = _admission("acute_cholecystitis", country)
    apply_source_control_courses(orders, drugs, country, "E1", "severe", _OPERATION_END, _ADMIT)
    day = datetime(2026, 3, 5)
    courses, _ = step_down_courses(orders, drugs, country, "E1", day)
    ((course, entry),) = courses
    oral = step_down_orders(course, entry, drugs, country, day, encounter_id="E1", patient_id="P1", ordered_by="DR1")
    cap_step_down_course(oral, entry, "severe", _OPERATION_END, day)
    # Operation + 4 days falls on 2026-03-07: the oral drug is given on 03-05 and 03-06.
    assert [o.duration_days for o in oral] == [2]


def test_an_escalation_antibiotic_ends_with_the_course() -> None:
    drugs, _ = _admission("acute_appendicitis", "us")
    (entry,) = drugs["escalation"]["us"]
    ordered = datetime(2026, 3, 5, 10, 0)
    assert escalation_course_days(entry, "severe", _OPERATION_END, ordered) == 2
    # A stay that escalates did not respond to the first-line drug: the complicated course whatever its severity.
    assert escalation_course_days(entry, "moderate", _OPERATION_END, ordered) == 2
    assert escalation_course_days(entry, "severe", _OPERATION_END, datetime(2026, 3, 9)) == 1


def _charted(order_id: str, *days: int) -> list[MedicationAdministration]:
    return [
        MedicationAdministration(order_id=order_id, scheduled_datetime=_ADMIT + timedelta(days=d), status="given")
        for d in days
    ]


def test_the_discharge_oral_drug_continues_the_days_of_the_course_left() -> None:
    drugs, orders = _admission("acute_appendicitis", "us")
    apply_source_control_courses(orders, drugs, "us", "E1", "severe", _OPERATION_END, _ADMIT)
    cefazolin = next(o for o in orders if o.drug_id == "cefazolin")
    both = [o.order_id for o in orders if o.drug_id in ("cefazolin", "metronidazole")]
    left = source_control_days_left(
        orders, [m for i in both for m in _charted(i, 0, 1, 2)], drugs, "us", "E1", "severe"
    )
    assert left == {
        "amoxicillin_clavulanate": cefazolin.duration_days - 3,
        "metronidazole": cefazolin.duration_days - 3,
    }
    done = source_control_days_left(
        orders, [m for i in both for m in _charted(i, *range(cefazolin.duration_days))], drugs, "us", "E1", "severe"
    )
    assert set(done.values()) == {0}
    assert source_control_days_left(orders, [], drugs, "us", "E1", "moderate") == {}


@pytest.mark.parametrize("disease", _DISEASES)
@pytest.mark.parametrize("country", _COUNTRIES)
def test_the_treatment_resistant_archetype_antibiotic_ends_with_the_course(disease: str, country: str) -> None:
    protocol = load_disease_protocol(disease).model_dump()
    starts = protocol["course_archetypes"]["treatment_resistant"]["treatment_modifications"]
    (entry,) = starts["day_2" if disease == "acute_cholecystitis" else "day_3"]["start"][country]
    for severity in ("moderate", "severe"):
        assert escalation_course_days(entry, severity, _OPERATION_END, datetime(2026, 3, 5, 10, 0)) == 2
