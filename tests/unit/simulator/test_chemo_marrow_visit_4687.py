"""A GemNabP visit's blood count carries the cycle day's marrow suppression and the neutrophil
count of its differential, which the count dose rule judges (Issues #4687, #4688)."""

from __future__ import annotations

from datetime import datetime

import pytest

from clinosim import determinism
from clinosim.locale.loader import load_chemo_regimens
from clinosim.modules.order.chemo_count_dose import decide_count_dose, rulesets_for, visit_counts
from clinosim.modules.staff.engine import StaffRoster
from clinosim.simulator.outpatient import _simulate_outpatient_visit
from clinosim.simulator.outpatient_oncology import visit_marrow_suppression
from clinosim.simulator.phases._healthcare_calendar import chemo_visit_spec
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit


def _course_patient() -> PatientProfile:
    return PatientProfile(patient_id="POP-000001", sex="M", age=68, height_cm=170.0, weight_kg=70.0)


def _visit(patient: PatientProfile, regimen: str, cycle: int, day: int, country: str = "US", seed: int = 7):
    return _simulate_outpatient_visit(
        patient=patient,
        visit_type="chemo_visit",
        visit_date=datetime(2026, 2, 10, 10, 0),
        roster=StaffRoster(),
        rng=determinism.default_rng(seed),
        chronic_code="C25",
        followup_spec=chemo_visit_spec(f"chemo_regimens:{regimen}", cycle, day),
        country=country,
    )


def _counts(record) -> dict[str, float]:
    return {r.lab_name: r.value for r in record.lab_results}


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_gemnabp_visit_results_the_neutrophil_count_with_its_cbc(country: str) -> None:
    labs = _counts(_visit(_course_patient(), "GemNabP", 2, 8, country))
    assert {"WBC", "Hb", "Hct", "Plt", "ANC"} <= set(labs)
    assert labs["ANC"] < labs["WBC"]


def test_the_count_dose_rule_judges_the_resulted_neutrophil_count() -> None:
    rule = load_chemo_regimens()["regimens"]["GemNabP"]["count_dose_rule"]
    ruleset = rulesets_for(rule, "US")[0]
    record = _visit(_course_patient(), "GemNabP", 2, 8)
    counts = visit_counts(rule, record.lab_results)
    assert set(counts) == {"ANC", "Plt", "WBC"}
    assert counts["ANC"] == _counts(record)["ANC"]
    # A neutrophil count in the reduce band alone (platelets good) reduces the Day-8 dose.
    assert decide_count_dose(ruleset, 8, {**counts, "ANC": 800.0, "Plt": 200000.0}).level == 1


def test_a_course_has_one_sensitivity_drawn_once() -> None:
    patient = _course_patient()
    spec = chemo_visit_spec("chemo_regimens:GemNabP", 1, 1)
    first = visit_marrow_suppression(patient, spec, 2026, determinism.default_rng(1))
    scores = dict(patient.visit_ledger.chemo_marrow_scores)
    assert len(scores) == 1 and first is not None
    # A later visit of the course (another stream) reads the same scores and draws nothing.
    rng = determinism.default_rng(2)
    state = rng.bit_generator.state
    visit_marrow_suppression(patient, chemo_visit_spec("chemo_regimens:GemNabP", 2, 15), 2026, rng)
    assert patient.visit_ledger.chemo_marrow_scores == scores
    assert rng.bit_generator.state == state


def test_the_same_options_give_the_same_counts() -> None:
    assert _counts(_visit(_course_patient(), "GemNabP", 2, 15)) == _counts(_visit(_course_patient(), "GemNabP", 2, 15))


def test_a_regimen_without_a_profile_is_not_suppressed() -> None:
    patient = _course_patient()
    assert (
        visit_marrow_suppression(
            patient, chemo_visit_spec("chemo_regimens:Trastuzumab_q3w", 2, 1), 2026, determinism.default_rng(1)
        )
        is None
    )
    assert patient.visit_ledger.chemo_marrow_scores == {}
    assert "ANC" not in _counts(_visit(patient, "Trastuzumab_q3w", 2, 1))


def test_a_recheck_of_a_delayed_day_1_states_the_days_waited() -> None:
    assert chemo_visit_spec("chemo_regimens:GemNabP", 2, 1, recheck=1)["chemo_waited_days"] == 7
    assert chemo_visit_spec("chemo_regimens:GemNabP", 2, 1)["chemo_waited_days"] == 0
