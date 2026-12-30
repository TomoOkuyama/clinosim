"""Generates the outpatient rehabilitation courses (series of visits) that follow a discharge to home.

A patient discharged home alive from an index stay of a disease named in
``reference_data/post_discharge_rehab.yaml`` attends, with that disease's
participation probability, a course of sessions of ``cardiac_rehabilitation``
or ``rehabilitation_outpatient`` (the protocol's ``recurring_schedule`` gives
the weekdays). The course is planned once, when the stay is dispatched: a
``rehab_visit`` event per session, queued like a calendar event and dispatched
by ``phases/_healthcare_calendar.py``. A session that falls in a later
inpatient stay is not held; one dated after the person left the population
(death) is dropped by the dispatcher's population gate; none is queued after
the snapshot.

Every draw (participation, start delay, session count, weekday pattern) comes
from the outpatient-calendar sub-RNG keyed by the person and the stay
(``derive_phase_rng``), like the post-discharge visit.

Background: see Issue #4680 for the discussion behind this module.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim.countries import country_slot
from clinosim.datafiles import load_validated_yaml
from clinosim.locale.loader import load_ambulatory_visit_length
from clinosim.modules.encounter.protocol import load_encounter_condition, protocol_min_age, recurring_schedule
from clinosim.seeding import PHASE_OUTPATIENT_CAL, derive_phase_rng
from clinosim.types.population import LifeEvent

if TYPE_CHECKING:
    from clinosim.simulator._dispatch import InpatientStayIndex

REHAB_VISIT_EVENT = "rehab_visit"
_HOME = "home"
_YAML = Path(__file__).resolve().parent / "reference_data" / "post_discharge_rehab.yaml"


class _DelayBand(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    first_day: int = Field(ge=1)
    last_day: int = Field(ge=1)
    weight: float = Field(gt=0)


class _SessionBand(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    min: int = Field(ge=1)
    max: int = Field(ge=1)
    weight: float = Field(gt=0)


class _Protocol(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    start_delay_bands: list[_DelayBand] = Field(min_length=1)
    session_bands: list[_SessionBand] = Field(min_length=1)
    max_course_days: dict[str, int] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _bands_are_proper(self) -> _Protocol:
        spans = [(b.first_day, b.last_day) for b in self.start_delay_bands]
        spans += [(b.min, b.max) for b in self.session_bands]
        if any(hi < lo for lo, hi in spans):
            raise ValueError("a band's upper end is below its lower end")
        for bands in (self.start_delay_bands, self.session_bands):
            if not math.isclose(sum(b.weight for b in bands), 1.0):
                raise ValueError("band weights must sum to 1")
        return self


class _Course(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    protocol: str
    participation: float = Field(ge=0, le=1)
    participation_with_procedure: float | None = Field(default=None, ge=0, le=1)
    procedure_types: list[str] = Field(default_factory=list)


class RehabCoursesFile(BaseModel):
    """Shape of ``post_discharge_rehab.yaml``; the diseases and protocols it
    names are checked against their registries."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    courses: dict[str, _Course]
    protocols: dict[str, _Protocol]

    @model_validator(mode="after")
    def _references_exist(self) -> RehabCoursesFile:
        from clinosim.modules.disease import known_disease_ids

        unknown = sorted(set(self.courses) - set(known_disease_ids()))
        if unknown:
            raise ValueError(f"courses name unknown diseases {unknown}")
        for disease, course in self.courses.items():
            if course.protocol not in self.protocols:
                raise ValueError(f"{disease}: protocol {course.protocol!r} has no entry under `protocols`")
            recurring_schedule(course.protocol)  # raises when the protocol has no recurring_schedule
        return self


@cache
def _load_rules() -> RehabCoursesFile:
    return RehabCoursesFile.model_validate(load_validated_yaml(_YAML, RehabCoursesFile))


def course_protocol(disease_id: str) -> str | None:
    """The rehabilitation protocol a stay of ``disease_id`` can lead to, or ``None``."""
    course = _load_rules().courses.get(disease_id)
    return course.protocol if course else None


def _sample_band(bands: list[Any], rng: np.random.Generator) -> Any:
    quantile = float(rng.random())
    cumulative = 0.0
    for band in bands:
        cumulative += band.weight
        if quantile < cumulative:
            return band
    return bands[-1]


def course_days(
    rng: np.random.Generator, disease_id: str, discharge: date, country: str, procedure_types: set[str] | None = None
) -> list[date]:
    """The session days of the course after a stay of ``disease_id`` discharged
    on ``discharge``; empty when the patient does not take part. The first
    session is the first of the drawn weekday pattern on or after the drawn
    start day; the sessions follow on the pattern up to the drawn count or the
    country's day limit of the course."""
    rules = _load_rules()
    course = rules.courses.get(disease_id)
    if course is None:
        return []
    share = course.participation
    # Issue #4699: a stay with one of the course's procedures attends more often.
    if course.participation_with_procedure is not None and set(course.procedure_types) & (procedure_types or set()):
        share = course.participation_with_procedure
    if rng.random() >= share:
        return []
    spec = rules.protocols[course.protocol]
    delay_band = _sample_band(spec.start_delay_bands, rng)
    delay = int(rng.integers(delay_band.first_day, delay_band.last_day + 1))
    count_band = _sample_band(spec.session_bands, rng)
    count = int(rng.integers(count_band.min, count_band.max + 1))
    patterns = recurring_schedule(course.protocol).weekday_patterns
    pattern = set(patterns[int(rng.integers(len(patterns)))])
    limit = spec.max_course_days.get(country_slot(country))
    day = discharge + timedelta(days=delay)
    first_date: date | None = None
    days: list[date] = []
    while len(days) < count:
        if day.weekday() in pattern:
            if first_date is None:
                first_date = day
            if limit is not None and (day - first_date).days >= limit:
                break
            days.append(day)
        day += timedelta(days=1)
    return days


def rehab_visit_events(record: Any, country: str, master_seed: int) -> list[LifeEvent]:
    """The ``rehab_visit`` events of the course after the stay ``record``, or
    none: not an index stay of a qualifying disease, a death, a discharge
    that is not to home, or a patient below the protocol's minimum age."""
    if record.deceased or not record.encounters:
        return []
    enc = record.encounters[0]
    diseases = record.condition_event.ground_truth_diseases
    disease_id = diseases[0] if diseases else ""
    protocol = course_protocol(disease_id)
    if protocol is None or not enc.discharge_datetime or str(enc.discharge_disposition) != _HOME:
        return []
    min_age = protocol_min_age(load_encounter_condition(protocol)) or 0
    if int(record.patient.age) < min_age:
        return []
    pid = record.patient.patient_id
    rng = derive_phase_rng(master_seed, PHASE_OUTPATIENT_CAL, f"{pid}|rehab_course|{enc.encounter_id}")
    return [
        LifeEvent(
            person_id=pid,
            event_type=REHAB_VISIT_EVENT,
            event_date=day,
            severity=0.0,
            condition_type="chronic_followup",
            disease_id=protocol,
            encounter_type="outpatient",
            protocol_source=protocol,
        )
        for day in course_days(
            rng, disease_id, enc.discharge_datetime.date(), country, {p.procedure_type for p in record.procedures}
        )
    ]


def session_overlaps_stay(
    stays: InpatientStayIndex, patient_records: list, person_id: str, start: datetime, protocol: str, country: str
) -> bool:
    """Whether an inpatient stay covers the session starting at ``start``, at
    its start or at the protocol's longest session's end. No RNG."""
    longest = int(load_ambulatory_visit_length(country)["visit_types"][protocol]["max"])
    return any(
        stays.active_at(patient_records, person_id, when) is not None
        for when in (start, start + timedelta(minutes=longest))
    )
