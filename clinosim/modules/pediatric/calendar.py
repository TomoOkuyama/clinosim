"""Generates the pediatric encounters that the schedule prescribes for a person's age band in a given
year, from pediatric_schedule.yaml. It takes a caller-supplied random generator, so the same
options give the same data. It adds pediatric visits to the generated calendar.

Reads `reference_data/pediatric_schedule.yaml` and, for a given person +
year, emits the pediatric encounters the schedule prescribes for their
age band. Foundation pass ships with an empty schema — the loader
returns `{}` and the generator returns `[]`, so integration into
`generate_healthcare_calendar` is byte-diff neutral.

Determinism notes:
- The generator accepts a caller-supplied `prng` (the per-person
  spawned generator already used by `generate_healthcare_calendar`), so
  the generator draws only from the person's own stream.
- The YAML load is cached via `@lru_cache` per resolved path. Pre-cache,
  the loader was called ~1.3× per patient during the healthcare-calendar
  build (1,325 calls / 19.6s cumulative on a JP p=1000 profile) because
  the schedule ran uncached inside the per-patient generator hot loop.
  Tests that mutate the schedule file can invalidate via
  ``load_pediatric_schedule.cache_clear()``.

See Issue #760.
"""

from __future__ import annotations

from datetime import date, timedelta
from functools import cache, lru_cache
from pathlib import Path
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from clinosim.age_bands import find_age_band_or_last, parse_age_band
from clinosim.datafiles import load_data_yaml
from clinosim.determinism import select_sha_bernoulli
from clinosim.modules._shared import random_day_of_month

_YAML_PATH = Path(__file__).parent / "reference_data" / "pediatric_schedule.yaml"

# Vital-sign fields an outpatient visit can measure (``VitalSignRecord``).
VitalField = Literal["temp", "hr", "bp", "rr", "spo2"]


class FixedAgeWindow(BaseModel):
    """Window of days of life, inclusive, in which a fixed-age visit is held."""

    model_config = ConfigDict(extra="forbid")

    min: int = Field(ge=0)
    max: int = Field(ge=0)

    @model_validator(mode="after")
    def _window_ordered(self) -> FixedAgeWindow:
        if self.min > self.max:
            raise ValueError("fixed_age_days.min > max")
        return self


class _Visit(BaseModel):
    """One scheduled pediatric visit type."""

    model_config = ConfigDict(extra="forbid")

    min_age: int = Field(ge=0)
    max_age: int = Field(ge=0)
    visits_per_year: list[int] = Field(min_length=1)
    encounter_type: Literal["outpatient"]
    disease_id: str = Field(min_length=1)
    visit_reason: dict[str, str] | str = ""
    # A visit held to give vaccines (reason Z23): placed on a day a dose of
    # the country's immunization schedule is due (Issue #2974).
    vaccination: bool = False
    # A vaccination visit that also catches up a series the child is behind
    # on (Issue #3282): the series' next dose, within the schedule's
    # ``catch_up_max_age_days``.
    catch_up: bool = False
    # Youngest age in days at the visit (Issue #2978): an acute-illness visit
    # is not held in the first 28 days of life, when a febrile infant is
    # admitted for a sepsis workup rather than seen as an outpatient.
    min_age_days: int = Field(default=0, ge=0)
    # A visit held once, at an age inside this window of days of life (Issue
    # #3566: the 1-month check). ``visits_per_year`` is not used for it; the
    # day and whether the family attends come from a dedicated hash sub-seed,
    # so no calendar stream moves.
    fixed_age_days: FixedAgeWindow | None = None

    @field_validator("visits_per_year")
    @classmethod
    def _non_negative(cls, counts: list[int]) -> list[int]:
        if any(c < 0 for c in counts):
            raise ValueError("visits_per_year must be non-negative counts")
        return counts

    @field_validator("visit_reason")
    @classmethod
    def _english(cls, reason: dict[str, str] | str) -> dict[str, str] | str:
        if isinstance(reason, dict) and not reason.get("en"):
            raise ValueError("visit_reason needs an English label")
        return reason

    @model_validator(mode="after")
    def _ordered(self) -> _Visit:
        if self.min_age > self.max_age:
            raise ValueError("min_age > max_age")
        if self.catch_up and not self.vaccination:
            raise ValueError("catch_up needs vaccination: true")
        if self.fixed_age_days is not None and (self.vaccination or self.min_age_days):
            raise ValueError("fixed_age_days cannot combine with vaccination or min_age_days")
        return self


class PrescriptionSpec(BaseModel):
    """One take-home prescription item of an acute visit (a short course)."""

    model_config = ConfigDict(extra="forbid")

    drug_id: str = Field(min_length=1)
    dose: str = Field(min_length=1)
    route: str = Field(min_length=1)
    frequency: str = Field(min_length=1)
    # Age band (years) -> course length in days.
    duration_days: dict[str, int] = Field(min_length=1)
    # What replaces this item when the child's recorded allergies rule the
    # drug out (Issue #3828); an item with none is simply not prescribed then.
    # One level only: the alternative has no alternative of its own.
    alternative: PrescriptionSpec | None = None

    @field_validator("alternative")
    @classmethod
    def _one_level(cls, alt: PrescriptionSpec | None) -> PrescriptionSpec | None:
        if alt is not None and alt.alternative is not None:
            raise ValueError("an alternative cannot carry an alternative of its own")
        return alt

    @field_validator("drug_id")
    @classmethod
    def _catalogued(cls, drug_id: str) -> str:
        from clinosim.codes.drugs import get_drug

        if get_drug(drug_id) is None:
            raise ValueError(f"drug {drug_id!r} is not in the drug catalog")
        return drug_id

    @field_validator("duration_days")
    @classmethod
    def _bands(cls, table: dict[str, int]) -> dict[str, int]:
        for band, days in table.items():
            parse_age_band(band)
            if days <= 0:
                raise ValueError(f"duration_days[{band!r}] must be positive")
        return table

    def course_days(self, age: int) -> int:
        """Course length for a child aged ``age`` (the last band when none covers it)."""
        return self.duration_days[find_age_band_or_last(list(self.duration_days), age)]


class Presentation(BaseModel):
    """Clinical picture of an acute pediatric visit (Issue #2873)."""

    model_config = ConfigDict(extra="forbid")

    vitals: list[VitalField] = Field(min_length=1)
    febrile_probability: float = Field(ge=0.0, le=1.0)
    # Visit state ("febrile" / "afebrile") -> state-var deltas.
    state_impact: dict[str, dict[str, float]] = Field(default_factory=dict)
    # Whether the illness involves the lung, so its inflammation lowers SpO2
    # (Issue #2987): bronchiolitis does, a URI or otitis media does not.
    pulmonary_involvement: bool
    prescriptions: list[PrescriptionSpec] = Field(default_factory=list)

    @field_validator("state_impact")
    @classmethod
    def _canonical_state_vars(cls, impact: dict[str, dict[str, float]]) -> dict[str, dict[str, float]]:
        from clinosim.modules.physiology.engine import canonical_state_vars

        bad_states = sorted(set(impact) - {"febrile", "afebrile"})
        if bad_states:
            raise ValueError(f"state_impact keys must be febrile / afebrile, got {bad_states}")
        unknown = sorted({var for deltas in impact.values() for var in deltas} - canonical_state_vars())
        if unknown:
            raise ValueError(f"state_impact names non-canonical state vars {unknown}")
        return impact

    @model_validator(mode="after")
    def _febrile_needs_impact(self) -> Presentation:
        if self.febrile_probability > 0 and "febrile" not in self.state_impact:
            raise ValueError("febrile_probability > 0 needs a state_impact.febrile block")
        return self

    def visit_state(self, encounter_id: str) -> Literal["febrile", "afebrile"]:
        """Whether the visit ``encounter_id`` is febrile — a stream-free draw,
        so no simulation RNG stream moves."""
        febrile = select_sha_bernoulli(f"pediatric-fever|{encounter_id}", self.febrile_probability)
        return "febrile" if febrile else "afebrile"


class _PediatricSchedule(BaseModel):
    """Shape of pediatric_schedule.yaml (validated at load)."""

    model_config = ConfigDict(extra="forbid")

    metadata: dict[str, Any] = Field(default_factory=dict)
    encounters: dict[str, _Visit] = Field(default_factory=dict)
    presentations: dict[str, Presentation] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _presentations_name_visits(self) -> _PediatricSchedule:
        visit_ids = {entry.disease_id for entry in self.encounters.values()}
        unknown = sorted(set(self.presentations) - visit_ids)
        if unknown:
            raise ValueError(f"presentations for unscheduled visits {unknown}")
        return self


@lru_cache(maxsize=8)
def _load_schedule(path: Path = _YAML_PATH) -> _PediatricSchedule:
    raw = load_data_yaml(path) or {}
    try:
        return _PediatricSchedule.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"pediatric_schedule.yaml at {path}: {exc}") from exc


@lru_cache(maxsize=8)
def load_pediatric_schedule(path: Path | None = None) -> dict[str, dict[str, Any]]:
    """Load and validate the pediatric encounter schedule.

    Returns a `{encounter_key: entry_dict}` mapping. Empty dict when the
    `encounters:` top-level block is missing or empty (foundation
    default). Raises `ValueError` on schema violations so a malformed
    edit surfaces at load time, not as a mysterious runtime miss.
    """
    config = _load_schedule(path) if path is not None else _load_schedule()
    return {key: entry.model_dump(exclude_none=True) for key, entry in config.encounters.items()}


@cache
def load_pediatric_schedule_labels() -> frozenset[str]:
    """Every ``disease_id`` anywhere in ``pediatric_schedule.yaml`` (the visit
    labels a ``disease_id`` / ``ground_truth_diseases`` value may carry)."""
    found: set[str] = set()

    def walk(node: object) -> None:
        if isinstance(node, dict):
            if isinstance(node.get("disease_id"), str):
                found.add(node["disease_id"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(load_data_yaml(_YAML_PATH) or {})
    return frozenset(found)


@cache
def catch_up_visit_reasons() -> frozenset[str]:
    """Every language's ``visit_reason`` of the vaccination visits flagged
    ``catch_up`` (Issue #3282) — the chief complaint such a visit carries."""
    out: set[str] = set()
    for entry in _load_schedule().encounters.values():
        if not entry.catch_up:
            continue
        reason = entry.visit_reason
        out.update(str(v) for v in (reason.values() if isinstance(reason, dict) else [reason]) if v)
    return frozenset(out)


@lru_cache(maxsize=4)
def _dose_windows(country: str) -> tuple[tuple[int, int, date], ...]:
    """(min_age_days, max_age_days, available_from) of every pediatric series
    dose in ``country``'s immunization schedule."""
    from clinosim.modules.immunization.engine import load_schedule, parse_schedule_date

    return tuple(
        (
            int(d["min_age_days"]),
            int(d["max_age_days"]),
            parse_schedule_date(str(v.get("available_from", "1900-01-01"))),
        )
        for v in load_schedule(country).values()
        if v.get("frequency") == "pediatric_series"
        for d in v.get("doses") or []
    )


def place_vaccination_visit(
    drawn: date,
    dob: date,
    year: int,
    min_age: int,
    max_age: int,
    country: str,
    taken: set[date] | None = None,
) -> date | None:
    """The day a vaccination visit drawn for ``drawn`` is held (Issue #2974).

    The visit is held inside a series dose window of ``country``'s schedule
    that opens in ``year`` and overlaps the visit's age band
    [``min_age``, ``max_age`` + 1) years, on the day of those windows nearest
    ``drawn``; None when no window opens in the year (no dose is due, so no
    visit). Calendar-year age and the fixed visit month otherwise put the
    visit before a window opens (10 y 10 m for the 11-year adolescent doses)
    or after it closes. Draws nothing.

    ``taken`` holds the opening days of the windows earlier visits of the
    year were placed in; they are skipped and the chosen one is added, so
    two visits are not held for the same doses.
    """
    year_start, year_end = date(year, 1, 1), date(year, 12, 31)
    band_start = _years_after(dob, min_age)
    band_end = _years_after(dob, max_age + 1) - timedelta(days=1)
    best_date: date | None = None
    best_open_date: date | None = None
    for lo_days, hi_days, available in _dose_windows(country):
        opens = dob + timedelta(days=lo_days)
        if not year_start <= opens <= year_end or (taken is not None and opens in taken):
            continue
        lo = max(opens, band_start, available)
        hi = min(dob + timedelta(days=hi_days), band_end, year_end)
        if lo > hi:
            continue
        day = min(max(drawn, lo), hi)
        if best_date is None or (abs((day - drawn).days), day, opens) < (
            abs((best_date - drawn).days),
            best_date,
            best_open_date,
        ):
            best_date, best_open_date = day, opens
    if taken is not None and best_open_date is not None:
        taken.add(best_open_date)
    return best_date


def _years_after(dob: date, years: int) -> date:
    try:
        return dob.replace(year=dob.year + years)
    except ValueError:  # 29 February
        return dob.replace(year=dob.year + years, day=28)


def _fixed_age_visit_day(person: Any, key: str, window: dict[str, Any], dob: date) -> date | None:
    """The day of the once-only fixed-age visit ``key`` (Issue #3566), or None
    when the family does not attend. The day in the window and the attendance
    both come from hash sub-seeds of the person and the entry, so no calendar
    stream is drawn from. Attendance follows the household's care-seeking
    motivation, the same rate that skips a year's routine visits."""
    from clinosim.determinism import sha_index, sha_quantile

    salt = f"pediatric-fixed-age|{key}|{person.person_id}"
    threshold = float(getattr(person, "care_seeking_threshold", 0.20) or 0.20)
    if sha_quantile(f"{salt}|attend") < threshold:
        return None
    lo, hi = int(window["min"]), int(window["max"])
    return dob + timedelta(days=lo + sha_index(f"{salt}|day", hi - lo + 1))


def is_acute_illness_condition(condition_id: str) -> bool:
    """Whether ``condition_id`` (a pediatric visit's ``visit_condition_id``) is
    an acute illness: a schedule ``disease_id`` with a ``presentations`` entry
    (Issue #3655). The one definition shared by the immunization enricher, the
    encounter-type mapping and the visit-note reason table."""
    return bool(condition_id) and condition_id in _load_schedule().presentations


def pediatric_presentation(visit_id: str) -> Presentation | None:
    """The clinical picture of the acute pediatric visit ``visit_id`` (a
    schedule ``disease_id``), or None for a preventive visit."""
    return _load_schedule().presentations.get(visit_id)


def generate_pediatric_events(
    person: Any,
    year: int,
    prng: np.random.Generator,
    schedule: dict[str, dict[str, Any]] | None = None,
    *,
    country: str | None,
) -> list[Any]:
    """Emit `LifeEvent` records for the pediatric encounters `person` should have this year.

    No-op when the loaded schedule is empty (foundation default) or when
    the person's age falls outside every registered entry's band. `prng`
    is expected to be a per-person spawn'd sub-generator.

    With ``country``, a vaccination visit is moved to a day a dose of that
    country's schedule is due, or dropped when none is due in the year
    (``place_vaccination_visit``); the draws are the same either way.
    """
    if schedule is None:
        schedule = load_pediatric_schedule()
    if not schedule:
        return []

    from clinosim.modules.population.engine import LifeEvent

    # Issue #1186 F4: `person.age` is the static age recorded at cohort
    # generation time. When the sim runs multiple years, a 6-year-old
    # recorded at sim start would be 8 by simulation year 2 — but the
    # scheduler previously kept using the static 6, so the pre-
    # kindergarten immunization visit (max_age=6) kept firing for
    # school-age children. Compute the person's actual age at the
    # scheduling year: `year - dob.year` when `date_of_birth` is
    # available; fall back to static `age` otherwise.
    static_age = int(getattr(person, "age", 0) or 0)
    dob = getattr(person, "date_of_birth", None)
    if dob is not None and hasattr(dob, "year"):
        age = int(year) - int(dob.year)
    else:
        age = static_age
    # No pediatric schedule applies for adults; early-return so we don't
    # touch the per-person rng for out-of-band ages (preserves the
    # empty-schedule invariant style for the >18 case).
    if age > 18:
        return []
    # Issue #1564: short-circuit for persons not yet
    # born in this cal_year. Newborns registered mid-sim appear in the
    # registry from year 0 of the sim (not from their birth year), and
    # ``generate_healthcare_calendar`` iterates every cal_year in the sim
    # window — without this guard the pediatric calendar would consume
    # one per-person rng draw per pre-birth year on the newborn's own
    # (position-K) stream. The initial cohort's rng streams are not
    # affected because ``spawn(N+K)`` returns the same first N streams as
    # ``spawn(N)``; this guard only avoids RNG waste on the newborn's own
    # stream and prevents a late-year schedule change from drifting the
    # newborn's own pediatric calendar via consumed draws.
    if age < 0:
        return []

    # Fixed-age visits (Issue #3566, the 1-month check) are placed by hash
    # sub-seeds and emitted in the year their day falls in; they come before
    # the care-seeking gate below, which draws from ``prng`` and must stay
    # the first draw of the calendar's stream.
    events: list[Any] = []
    if dob is not None and hasattr(dob, "year"):
        for key, entry in schedule.items():
            window = entry.get("fixed_age_days")
            if not window or not int(entry["min_age"]) <= age <= int(entry["max_age"]):
                continue
            fixed_day = _fixed_age_visit_day(person, key, window, dob)
            if fixed_day is not None and fixed_day.year == year:
                events.append(
                    LifeEvent(
                        person_id=person.person_id,
                        event_type="pediatric_visit",
                        event_date=fixed_day,
                        severity=0.0,
                        condition_type="pediatric",
                        disease_id=entry["disease_id"],
                        encounter_type=entry.get("encounter_type", "outpatient"),
                        protocol_source=f"pediatric:{key}",
                    )
                )

    # Issue #922 — care-seeking participation gate.
    #
    # Well-child + immunization visits have severity=0.0, so they bypass
    # the standard `severity > care_seeking_threshold` gate that filters
    # adult acute events. Without a participation gate, EVERY 0-4 child
    # accumulates 5-11 preventive encounters/year and clears any
    # subsequent care-seeking / emit filter, over-representing pediatric
    # patients in the emitted cohort by ~3× vs MHLW 患者調査 2020.
    #
    # The `care_seeking_threshold` on the person represents how motivated
    # the household is to seek/attend care (locale + age-band tuned via
    # ``demographics.yaml``'s ``care_seeking.age_conditional`` — Issue
    # #922). A Bernoulli draw here skips this year's entire pediatric
    # schedule when the parents are less-engaged, dropping pediatric
    # patients out of the emitted cohort proportionally to real MHLW /
    # NAMCS well-child participation attrition (health-literacy gradient
    # + missed-appointment rate). Draws from the per-person spawned rng,
    # not the master RNG.
    threshold = float(getattr(person, "care_seeking_threshold", 0.20) or 0.20)
    if prng.random() < threshold:
        return events

    for key, entry in schedule.items():
        if age < int(entry["min_age"]) or age > int(entry["max_age"]):
            continue
        if entry.get("fixed_age_days"):
            continue  # placed above
        # Uniform sample from the `visits_per_year` list (a list of allowed
        # counts, e.g. [6, 7, 8] for infants — accommodates the AAP well-child
        # schedule's per-year variance rather than a single fixed count).
        n_visits = int(prng.choice(entry["visits_per_year"]))
        if n_visits <= 0:
            continue
        taken: set[date] = set()
        # Space visits evenly across the year with per-visit day jitter.
        for i in range(n_visits):
            month = min(12, max(1, int((12 * (i + 0.5)) / max(1, n_visits))))
            day = random_day_of_month(prng, year, month)
            visit_day = date(year, month, day)
            if entry.get("vaccination") and country and dob is not None and hasattr(dob, "year"):
                placed = place_vaccination_visit(
                    visit_day, dob, year, int(entry["min_age"]), int(entry["max_age"]), country, taken
                )
                if placed is None:
                    continue
                visit_day = placed
            if dob is not None and hasattr(dob, "year") and (visit_day - dob).days < int(entry.get("min_age_days", 0)):
                continue  # drawn above, so the rest of the calendar is unchanged
            events.append(
                LifeEvent(
                    person_id=person.person_id,
                    event_type="pediatric_visit",
                    event_date=visit_day,
                    severity=0.0,
                    condition_type="pediatric",
                    disease_id=entry["disease_id"],
                    encounter_type=entry.get("encounter_type", "outpatient"),
                    protocol_source=f"pediatric:{key}",
                )
            )
    return events
