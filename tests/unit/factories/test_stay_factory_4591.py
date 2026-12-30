"""``stay_factory``, ``record_factory`` and the two test-only stay knobs (Issue #4591).

A test reaches a path by forcing it, not by choosing a seed: the factory builds
the stay and fails naming the fired-counter path that did not fire.
"""

from __future__ import annotations

from datetime import date

import pytest

from clinosim.types.config import ForcedScenario
from clinosim.types.output import CIFPatientRecord

pytestmark = pytest.mark.unit


def test_stay_factory_returns_a_typed_record_and_a_list_for_a_count(stay_factory) -> None:
    record = stay_factory("bacterial_pneumonia", severity="moderate")
    assert isinstance(record, CIFPatientRecord)
    records = stay_factory("bacterial_pneumonia", severity="moderate", count=2)
    assert isinstance(records, list) and len(records) == 2


def test_stay_factory_fails_naming_the_path_that_did_not_fire(stay_factory) -> None:
    with pytest.raises(AssertionError, match=r"no\.such\.counter") as excinfo:
        stay_factory("bacterial_pneumonia", expect=["no.such.counter"])
    assert "bacterial_pneumonia" in str(excinfo.value)


def test_stay_factory_accepts_a_path_that_fired(stay_factory) -> None:
    stay_factory(
        "acute_mi",
        severity="moderate",
        complications={"gi_bleeding": 3},
        alive_through_day=3,
        expect=["complication.stop_markers.hold_anticoagulation"],
    )


def test_stay_factory_fails_on_an_unknown_complication(stay_factory) -> None:
    with pytest.raises(ValueError, match="no_such_thing"):
        stay_factory("bacterial_pneumonia", complications={"no_such_thing": 2})


def test_record_factory_makes_a_minimal_record(record_factory) -> None:
    record = record_factory("POP-000009", age=45, sex="F")
    assert isinstance(record, CIFPatientRecord)
    assert (record.patient.patient_id, record.patient.age, record.patient.sex) == ("POP-000009", 45, "F")
    assert record_factory(documents=[]).documents == []
    with pytest.raises(TypeError):
        record_factory(no_such_field=1)


def test_the_new_fields_are_unset_by_default_and_validated() -> None:
    scenario = ForcedScenario(disease_id="sepsis")
    assert scenario.force_death_day is None and scenario.force_alive_through_day is None
    for field in ("force_death_day", "force_alive_through_day"):
        with pytest.raises(ValueError):
            ForcedScenario(disease_id="sepsis", **{field: 0})


@pytest.mark.parametrize("country", ["US", "JP"])
@pytest.mark.parametrize("day", [2, 4])
def test_force_death_day_ends_the_stay_in_death_on_that_day(stay_factory, country: str, day: int) -> None:
    record = stay_factory("bacterial_pneumonia", country=country, severity="severe", death_day=day)
    assert record.deceased and record.death_day == day
    enc = record.encounters[0]
    died_at = enc.discharge_datetime
    assert died_at.date() == date(2024, 6, 15 + day)
    assert all(v.recorded_datetime <= died_at for v in record.vital_signs)
    assert all(m.scheduled_datetime <= died_at for m in record.medication_administrations)
    assert all(r.result_datetime <= died_at for r in record.lab_results)
    assert all(o.ordered_datetime <= died_at for o in record.orders)


def test_force_death_day_consumes_the_same_random_stream_as_a_stay_without_it(stay_factory) -> None:
    """The mortality draw is made either way, so the measured course up to the death is the unforced stay's."""
    forced = stay_factory("bacterial_pneumonia", severity="severe", death_day=4)
    free = stay_factory("bacterial_pneumonia", severity="severe")
    assert not free.deceased  # the unforced stay is a survivor stay, so the two differ only by the forced death

    def first_day_bp(record: CIFPatientRecord) -> list:
        day_end = record.encounters[0].admission_datetime.replace(hour=23, minute=59)
        return [
            (v.recorded_datetime, v.systolic_bp)
            for v in record.vital_signs
            if v.systolic_bp and v.recorded_datetime <= day_end
        ]

    assert first_day_bp(forced) == first_day_bp(free) != []


@pytest.mark.parametrize("seed", [40, 41, 42, 43])
def test_force_alive_through_day_reaches_a_complication_forced_on_that_day(stay_factory, seed: int) -> None:
    record = stay_factory(
        "acute_mi",
        severity="moderate",
        archetype="smooth_recovery",
        patient={"age": 74, "sex": "M"},
        complications={"gi_bleeding": 3},
        alive_through_day=3,
        seed=seed,
    )
    assert not record.deceased
    onsets = [(c["name"], c["onset_day"]) for c in record.complications_occurred if isinstance(c, dict)]
    assert ("gi_bleeding", 3) in onsets
    enc = record.encounters[0]
    assert (enc.discharge_datetime - enc.admission_datetime).days >= 3


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_force_alive_through_day_ignores_a_mortality_draw_before_that_day(stay_factory, seed: int) -> None:
    record = stay_factory(
        "sepsis",
        severity="severe",
        archetype="sudden_deterioration",
        patient={"age": 90, "sex": "M"},
        alive_through_day=3,
        seed=seed,
    )
    assert not record.deceased or record.death_day > 3
