"""Derives a patient's adult vaccine history from age, sex and a country schedule (eligibility age,
availability date, season and coverage). The vaccine codes (CVX) live in clinosim.codes and the
schedules in clinosim/locale/<country>/. It sets the Immunization records of the generated output.

It belongs to the enrichers that are always on because the data they add is near-essential: without
it a record would be clinically inconsistent (AD-55).

Pure functions deriving a patient's adult vaccine history from demographics and a
locale schedule (eligibility age, availability date, season, age/sex coverage).
Codes (CVX) live in clinosim.codes; schedules in clinosim/locale/<country>/.
"""

from __future__ import annotations

import calendar
import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from typing import Any, NamedTuple

import numpy as np

from clinosim import determinism
from clinosim.age_bands import age_in_years, lookup_age_band
from clinosim.countries import load_optional_country_yaml
from clinosim.country_profile import country_profile
from clinosim.modules._shared import get_attr_or_key as _get
from clinosim.modules._shared import set_attr_or_key as _set
from clinosim.seeding import ENRICHER_SEED_OFFSETS, derive_sub_seed

# ---------------------------------------------------------------------------
# Immunization event recording (Issue #637)
# ---------------------------------------------------------------------------

IMMUNIZATION_NOT_DONE_RECORDING_RATE: float = 0.02
"""Per-scheduled-dose probability of emitting a
``status="not-done"`` ImmunizationRecord when the coverage draw
fails. Represents the explicit-refusal / deferral rate that clinics
DO document, distinct from silent no-shows.

Empirical tuning for the synthetic simulator: 2% matches the
observed inpatient / clinic documentation rate for declined
vaccinations. Firing rate does not depend on freq; the value is shared
by every scheduling branch (annual / every_n_years / once /
pediatric_series) and the maternal Tdap pass."""


def _det_hash(*args: object) -> int:
    """Deterministic hash for use in seeded output paths.

    Python's builtin :func:`hash` on strings is salted per-interpreter (see
    ``PYTHONHASHSEED``), so two runs of the same clinosim invocation produce
    different lot numbers. This was found through the
    reproduce.sh determinism gate — the immunization ``lotNumber`` was the
    only field in the whole FHIR bundle that varied across runs at a fixed
    seed. This helper substitutes ``hashlib.sha256`` so the value is
    reproducible.
    """
    key = repr(args).encode("utf-8")
    return int(hashlib.sha256(key).hexdigest(), 16)


def _unit_hash(*args: object) -> float:
    """A deterministic uniform value in [0, 1) from ``args`` (sha256), for a
    draw that must not consume the patient's RNG stream."""
    return (_det_hash(*args) % 10**9) / 10**9


def synthetic_lot_number(cvx: str, occurrence: date) -> str:
    """Synthetic manufacturer-style lot number ``L<MFR>-<YYYYMM>-<BATCH>``.

    MFR is derived from the schedule entry's CVX, BATCH from (CVX, year,
    month). A structural placeholder for FHIR ``Immunization.lotNumber``,
    not an authoritative lot.
    """
    mfr = f"{(_det_hash(cvx) % 900 + 100):03d}"
    batch = f"{(_det_hash(cvx, occurrence.year, occurrence.month) % 900 + 100):03d}"
    return f"L{mfr}-{occurrence.year:04d}{occurrence.month:02d}-{batch}"


def lot_cvx_by_cvx(schedule: dict) -> dict[str, str]:
    """CVX (the entry's and its products') → the schedule entry's CVX, the
    key :func:`synthetic_lot_number` derives a dose's lot from."""
    out: dict[str, str] = {}
    for v in schedule.values():
        for cvx in {str(v["cvx"])} | {str(p["cvx"]) for p in v.get("products") or []}:
            out.setdefault(cvx, str(v["cvx"]))
    return out


def redate(imm: Any, day: date, lot_cvx: str) -> None:
    """Move ``imm`` to ``day`` (Issue #3282): a given dose's lot is
    regenerated for the new date (keyed by ``lot_cvx``, the schedule entry's
    CVX), so no lot is dated after its administration. A declined dose has
    no lot."""
    _set(imm, "occurrence_date", day)
    if (_get(imm, "status", "completed") or "completed") == "completed":
        _set(imm, "lot_number", synthetic_lot_number(lot_cvx, day))


def _sample_declined(rng: np.random.Generator, coverage: float) -> bool:
    """Whether a dose the coverage draw skipped is charted as declined.

    A vaccine the patient is not eligible for at this age (coverage 0) is never
    charted as refused (Issue #2868: adults got a "patient refused" pediatric
    flu dose beside their adult one), and draws nothing.
    """
    return coverage > 0 and bool(rng.random() < IMMUNIZATION_NOT_DONE_RECORDING_RATE)


# Issue #1771 — canonical well-child visit anchor ages, in days from
# birth. ACIP recommends routine infant vaccinations be co-administered
# at the well-child visits scheduled at 2 / 4 / 6 / 9 / 12 / 15 / 18
# months and the pre-school 4-6-year visit. The pediatric_series dose
# windows in `locale/{us,jp}/immunization_schedule.yaml` are drawn
# around these anchors; snapping to the anchor collapses the ~5 per-dose
# random offsets into one per-anchor date so the same-day consolidator
# bundles all co-administered CVXs into one encounter.
_WELL_CHILD_ANCHOR_AGE_DAYS: tuple[int, ...] = (
    60,  # 2 months
    120,  # 4 months
    180,  # 6 months
    270,  # 9 months
    365,  # 12 months
    455,  # 15 months
    540,  # 18 months
    730,  # 24 months
    1825,  # 5 years (4-6y window pre-school visit)
)


def _well_child_anchor_for_window(min_day: int, max_day: int) -> int | None:
    """Return the first canonical well-child anchor age (days) that
    falls inside ``[min_day, max_day]``, or None when the window contains
    no canonical anchor (caller falls through to the pre-fix random
    offset path)."""
    for anchor in _WELL_CHILD_ANCHOR_AGE_DAYS:
        if min_day <= anchor <= max_day:
            return anchor
    return None


def _snap_dose_date_to_well_child(dob: date, min_day: int, max_day: int, pid: str) -> date:
    """Return the occurrence date for a pediatric_series dose, snapped
    to a well-child visit anchor when the window contains one.

    Doses whose windows share the same canonical anchor (e.g. DTaP + Hib
    + PCV13 + IPV all at [60, 90]) land on the SAME date for the same
    patient — the same-day consolidator folds them into one
    encounter. Different anchors (2mo vs 4mo) stay on different days,
    so the schedule still produces the expected well-child visit cadence.

    A 0..+6-day deterministic scatter keyed by ``(pid, anchor)``
    prevents every infant in the cohort from being vaccinated on
    byte-identical anchor days (real well-child visits scatter past the
    anchor age by 0-2 weeks). The scatter is one-sided (0..+6, not
    ±3) so that doses whose min_day equals the anchor age (e.g. [60, 90]
    with anchor 60) do not have part of their scatter clamped away —
    that would make them diverge by 1 day from doses with min_day < anchor
    (e.g. [30, 90]) even though both target the same well-child visit,
    producing a spurious ~1-day-apart pair of encounters.

    No well-child anchor in the window → the dob + min_day floor is used
    (the pre-#1771 random-offset path, after the caller discards its
    rng draw to preserve cursor identity).
    """
    anchor = _well_child_anchor_for_window(min_day, max_day)
    if anchor is None:
        # Window outside the ACIP well-child regime (e.g. a late booster
        # scheduled only at 1500-1600 days). Caller already discarded
        # the rng draw; land at min_day for determinism.
        return date.fromordinal(dob.toordinal() + min_day)
    scatter = _det_hash(pid, anchor) % 7  # 0..+6 days
    anchor_target = dob.toordinal() + anchor + scatter
    # Clamp into the yaml-declared window.
    anchor_target = max(dob.toordinal() + min_day, min(dob.toordinal() + max_day, anchor_target))
    return date.fromordinal(anchor_target)


@lru_cache(maxsize=2)
def load_schedule(country: str) -> dict:
    """Load the immunization schedule for ``country``. Returns ``{}`` for a
    country without the file or without a profile, rather than silently
    falling back to US data."""
    vaccines = load_optional_country_yaml(country, "immunization_schedule.yaml").get("vaccines", {})
    _check_programs(vaccines)
    _check_schedule_kinds(vaccines)
    return vaccines


_PROGRAMS = ("routine", "voluntary")


def _check_programs(vaccines: dict) -> None:
    """Typo guard for the ``program`` / ``routine_from_age`` keys (Issue #3660)."""
    for name, v in vaccines.items():
        program = v.get("program", "routine")
        if program not in _PROGRAMS:
            raise ValueError(f"immunization schedule {name!r}: program {program!r} not in {_PROGRAMS}")
        if "routine_from_age" in v and (program != "voluntary" or int(v["routine_from_age"]) < 0):
            raise ValueError(f"immunization schedule {name!r}: routine_from_age needs program voluntary and age >= 0")


_SCHEDULE_KINDS = ("annual", "every_n_years", "once", "pediatric_series")


def _check_schedule_kinds(vaccines: dict) -> None:
    """``frequency`` of a vaccine names how its doses are scheduled. The scheduling code branches on these four
    words; another word would be scheduled as ``once`` (the last branch) without a message."""
    for name, v in vaccines.items():
        if v.get("frequency") not in _SCHEDULE_KINDS:
            raise ValueError(
                f"immunization schedule {name!r}: frequency {v.get('frequency')!r} not in {_SCHEDULE_KINDS}"
            )


def vaccine_program(country: str, cvx: str, age_years: int | None) -> str:
    """The program of a ``cvx`` dose given at ``age_years`` (Issue #3660):
    ``"voluntary"`` for a schedule entry marked so and, with
    ``routine_from_age``, below that age; else ``"routine"`` (also for a
    vaccine the schedule does not list). Only the JP schedule carries
    ``program``, so every other country is ``"routine"``."""
    for vaccine in load_schedule(country).values():
        codes = {str(vaccine.get("cvx"))} | {str(p["cvx"]) for p in vaccine.get("products") or []}
        if str(cvx) not in codes:
            continue
        if vaccine.get("program", "routine") != "voluntary":
            return "routine"
        from_age = vaccine.get("routine_from_age")
        if from_age is not None and age_years is not None and age_years >= int(from_age):
            return "routine"
        return "voluntary"
    return "routine"


@lru_cache(maxsize=4)
def _vaccine_yj_table(country: str) -> dict[str, str] | None:
    """The ``vaccine_yj`` table of ``country``'s schedule (CVX -> YJ code), or
    ``None`` when the schedule has none. Cached: the schedule YAML is parsed
    once per country, not once per vaccine dose (Issue #4978)."""
    schedule = load_optional_country_yaml(country, "immunization_schedule.yaml")
    if "vaccine_yj" not in schedule:
        return None
    return {str(k): str(v) for k, v in (schedule["vaccine_yj"] or {}).items()}


def records_vaccines_with_yj(country: str) -> bool:
    """Whether ``country`` records its vaccines with YJ drug codes instead of CVX
    (Issue #4978): its schedule has a ``vaccine_yj`` table (JP; the US has none)."""
    return _vaccine_yj_table(country) is not None


def vaccine_yj(country: str, cvx: str) -> str:
    """The YJ drug code ``country`` records ``cvx`` with (Issue #4978), from the
    ``vaccine_yj`` table of its schedule; ``""`` for a vaccine without one."""
    return (_vaccine_yj_table(country) or {}).get(str(cvx), "")


@lru_cache(maxsize=2)
def _administration_sites(country: str) -> dict[str, list[dict]]:
    """Route key -> age-banded SNOMED sites of ``country``'s schedule (Issue #3005)."""
    return load_optional_country_yaml(country, "immunization_schedule.yaml").get("administration_sites", {}) or {}


@dataclass(frozen=True)
class VaccineAdministration:
    """How a dose of a vaccine is given (Issue #3005): the ``route`` key of
    ``codes/data/snomed-maps.yaml``, the SNOMED body ``site`` (``None`` for an
    oral dose) and the volume ``dose_ml`` (``None`` when the label states no
    fixed volume)."""

    route: str
    site: str | None
    dose_ml: float | None


def vaccine_order_drug(country: str, cvx: str) -> str:
    """The drug id (``codes/data/drugs.yaml``) of the order behind a dose of
    ``cvx`` given during an inpatient stay (``order_drug_id`` of the vaccine in
    ``country``'s schedule); ``""`` for a vaccine with none (Issue #3688)."""
    for vaccine in load_schedule(country).values():
        codes = {str(vaccine.get("cvx"))} | {str(p["cvx"]) for p in vaccine.get("products") or []}
        if str(cvx) in codes and vaccine.get("order_drug_id"):
            return str(vaccine["order_drug_id"])
    return ""


def vaccine_administration(country: str, cvx: str, age_months: int | None) -> VaccineAdministration | None:
    """The route, site and dose of a ``cvx`` dose given at ``age_months`` from
    ``country``'s schedule (``administration`` of the vaccine, sites from
    ``administration_sites``); ``None`` for a vaccine the schedule does not list.
    An unknown age takes the adult (last) band."""
    for vaccine in load_schedule(country).values():
        codes = {str(vaccine.get("cvx"))} | {str(p["cvx"]) for p in vaccine.get("products") or []}
        admin = vaccine.get("administration") or {}
        if str(cvx) not in codes or not admin.get("route"):
            continue
        route = str(admin["route"])

        def _band(rows: list[dict]) -> dict | None:
            for row in rows:
                limit = row.get("max_age_months")
                if limit is None or (age_months is not None and age_months <= int(limit)):
                    return row
            return None

        site_row = _band(_administration_sites(country).get(route) or [])
        dose_row = _band(admin.get("dose_ml_by_age") or [])
        dose = dose_row.get("ml") if dose_row else admin.get("dose_ml")
        return VaccineAdministration(
            route=route,
            site=str(site_row["site"]) if site_row else None,
            dose_ml=float(dose) if dose is not None else None,
        )
    return None


def _age_on(dob: date | None, on: date, fallback_age: int) -> int:
    years = age_in_years(dob, on)
    return fallback_age if years is None else years


def _coverage(cov: dict, age: int, sex: str) -> float:
    ms = lookup_age_band(cov, age, None)
    if ms is None:
        return 0.0
    return float(ms.get(sex, next(iter(ms.values()))))


def parse_schedule_date(d: str) -> date:
    y, m, day = (int(x) for x in d.split("-"))
    return date(y, m, day)


def _safe_date(year: int, month: int, day: int) -> date:
    """Construct a date, clamping Feb 29 to Feb 28 in non-leap years."""
    try:
        return date(year, month, day)
    except ValueError:
        return date(year, month, day - 1)


# Issue #921: flu seasons span calendar year boundaries. Months whose integer
# value is >= _SEASON_ANCHOR_MONTH belong to the season-start calendar year;
# months < _SEASON_ANCHOR_MONTH roll into the following calendar year.
# 6 (June) safely separates the northern-hemisphere flu season (Sep-Feb) from
# its opposite off-season half, so months 6..12 anchor to season_yr and 1..5
# roll to season_yr+1. Both US and JP flu seasons stay well inside those halves.
_SEASON_ANCHOR_MONTH = 6


def flu_season_of(day: date) -> int:
    """The flu season (its start year) that ``day`` belongs to."""
    return day.year if day.month >= _SEASON_ANCHOR_MONTH else day.year - 1


def _band_lookup(bands: dict, age: int) -> float:
    """Look up an age-banded numeric value ("18-49" -> 0.4). Returns 0.0 when
    ``bands`` is falsy or the age falls outside every band. Used by both
    coverage_by_age_sex (with a sex-dimension nested) and wave epoch age_weight
    (flat)."""
    return float(lookup_age_band(bands, age, 0.0))


def _sample_flu_month(
    seasonal_dist: dict[str, float],
    season_yr: int,
    start: date,
    as_of: date,
    rng: np.random.Generator,
) -> date | None:
    """Sample a (year, month) for a flu dose in the flu season anchored at
    season_yr. Returns a date-of-month-1 or None if no configured month falls
    within [start, as_of]. See :data:`_SEASON_ANCHOR_MONTH` for the wrap rule.

    Weights are relative — normalized across the surviving candidates so a
    partly-clipped season still samples from a proper distribution.
    """
    candidates: list[tuple[int, int]] = []
    weights: list[float] = []
    for m_str, w in seasonal_dist.items():
        m = int(m_str)
        yr = season_yr if m >= _SEASON_ANCHOR_MONTH else season_yr + 1
        first = date(yr, m, 1)
        last = _safe_date(yr, m, 28)
        # month is eligible if any day inside it overlaps [start, as_of]
        if last < start or first > as_of:
            continue
        candidates.append((yr, m))
        weights.append(float(w))
    if not candidates:
        return None
    total = sum(weights)
    if total <= 0:
        return None
    probs = [w / total for w in weights]
    idx = int(rng.choice(len(candidates), p=probs))
    yr, m = candidates[idx]
    return date(yr, m, 1)


@lru_cache(maxsize=8192)
def _clinic_days(lo: date, hi: date, country: str) -> tuple[date, ...]:
    """The clinic days of ``country`` within ``lo`` .. ``hi``. Mostly whole months, asked for again for every patient
    (Issue #5276)."""
    from clinosim.locale.clinic_calendar import is_clinic_day

    span = (lo + timedelta(days=n) for n in range((hi - lo).days + 1))
    return tuple(d for d in span if is_clinic_day(d, country))


def _clinic_day_in(lo: date, hi: date, country: str | None, *key: object) -> date | None:
    """A clinic day of ``country`` within ``lo`` .. ``hi`` chosen by sha256 of
    ``key`` (no rng draw); ``lo`` when the country is unknown; ``None`` when no
    clinic day lies in the range."""
    if lo > hi:
        return None
    if country is None:
        return lo
    days = _clinic_days(lo, hi, country)
    return days[_det_hash(*key) % len(days)] if days else None


def _flu_clinic_day(month_day: date, lo: date, hi: date, country: str | None, *key: object) -> date:
    """The day of ``month_day``'s month a flu dose is given (Issue #3683): one
    of the month's clinic days within ``lo`` .. ``hi``, chosen by sha256 of
    ``key`` so no rng stream gains a draw. ``month_day`` itself when the
    country is unknown or no clinic day of the month lies in the range."""
    if country is None:
        return month_day
    month_days = calendar.monthrange(month_day.year, month_day.month)[1]
    first = month_day.replace(day=1)
    day = _clinic_day_in(max(lo, first), min(hi, month_day.replace(day=month_days)), country, *key, "flu-day")
    return day or month_day


def add_first_season_flu_doses(
    imms: list,
    patient: Any,
    schedule: dict,
    as_of: date,
    country: str | None,
    record_start: date | None = None,
) -> list:
    """``imms`` with the second first-season flu dose of a child (Issue #3684).

    For the annual entry carrying ``first_season_second_dose``: a child whose
    first completed flu dose is given under ``max_age_months`` and whose
    licensure floor is inside the entry's ``history_years`` (so no earlier dose
    is unknown) gets a second dose at least ``min_interval_days`` later on a
    clinic day of the same flu season; a dose after ``as_of`` is not added
    (Issue #5163: the day does not depend on ``as_of``; ``history_years``
    is measured from ``record_start``, ``as_of`` when ``None``). The pair
    carries ``dose_number`` 1 and 2. Deterministic, no rng draw (the day is a
    sha256 pick); other children and countries are returned unchanged."""
    from clinosim.types.encounter import ImmunizationRecord

    dob = _get(patient, "date_of_birth", None)
    pid = str(_get(patient, "patient_id", "") or "")
    if not isinstance(dob, date):
        return imms
    anchor = record_start or as_of
    for v in schedule.values():
        rule = v.get("first_season_second_dose")
        if v.get("frequency") != "annual" or not rule:
            continue
        codes = {str(v["cvx"])} | {str(p["cvx"]) for p in v.get("products") or []}
        flu = sorted(
            (
                i
                for i in imms
                if str(_get(i, "vaccine_cvx", "")) in codes
                and (_get(i, "status", "completed") or "completed") == "completed"
            ),
            key=lambda i: _get(i, "occurrence_date"),
        )
        if not flu:
            continue
        first = flu[0]
        day = _get(first, "occurrence_date")
        months = (day.year - dob.year) * 12 + day.month - dob.month - (day.day < dob.day)
        history_years = v.get("history_years")
        floor = licensed_from(v, dob) or dob
        if months > int(rule["max_age_months"]):
            continue
        if history_years is not None and floor < _safe_date(anchor.year - int(history_years), anchor.month, anchor.day):
            continue
        season = flu_season_of(day)
        if any(flu_season_of(_get(i, "occurrence_date")) == season for i in flu[1:]):
            continue
        # The season runs to the day before the next season's anchor month.
        season_end = date(season + 1, _SEASON_ANCHOR_MONTH, 1) - timedelta(days=1)
        second_day = _clinic_day_in(
            day + timedelta(days=int(rule["min_interval_days"])),
            season_end,
            country,
            pid,
            str(v["cvx"]),
            season,
            "flu-dose-2",
        )
        if second_day is None:
            continue
        _set(first, "dose_number", 1)
        if second_day > as_of:
            continue
        imms.append(
            ImmunizationRecord(
                vaccine_cvx=product_cvx(v, second_day),
                occurrence_date=second_day,
                dose_number=2,
                primary_source=bool(_get(first, "primary_source", True)),
                administered_by=str(_get(first, "administered_by", "") or ""),
                lot_number=synthetic_lot_number(str(v["cvx"]), second_day),
            )
        )
    imms.sort(key=lambda r: _get(r, "occurrence_date"))
    return imms


def _sample_wave_epoch_date(
    wave_epochs: list[dict],
    start: date,
    as_of: date,
    age_at: int,
    rng: np.random.Generator,
) -> date | None:
    """Sample a date for a once-in-a-lifetime vaccine following a wave-epoch
    model. Two-stage sampling:

    1. Pick an epoch weighted by ``age_weight[band]``, filtered to epochs whose
       window intersects [start, as_of].
    2. Within the sampled epoch enumerate every (year, month) that has a
       positive ``monthly_curve`` weight AND overlaps the clipped window; pick
       one weighted by curve, then pick a day uniformly inside the valid range
       of that month.

    Returns None if no epoch survives filtering (patient window falls entirely
    outside every epoch, or every eligible epoch has zero age_weight for this
    band). Callers should skip emission in that case rather than fall through.
    """
    # Stage 1: epoch selection.
    epoch_choices: list[tuple[dict, date, date]] = []
    epoch_weights: list[float] = []
    for epoch in wave_epochs:
        e_start = parse_schedule_date(epoch["start"])
        e_end = parse_schedule_date(epoch["end"])
        w_start = max(e_start, start)
        w_end = min(e_end, as_of)
        if w_start > w_end:
            continue
        w = _band_lookup(epoch.get("age_weight", {}), age_at)
        if w <= 0:
            continue
        epoch_choices.append((epoch, w_start, w_end))
        epoch_weights.append(w)
    if not epoch_choices:
        return None
    total = sum(epoch_weights)
    probs = [w / total for w in epoch_weights]
    idx = int(rng.choice(len(epoch_choices), p=probs))
    epoch, w_start, w_end = epoch_choices[idx]

    # Stage 2: (year, month) within the clipped epoch window.
    curve = epoch.get("monthly_curve", {}) or {}
    ym_candidates: list[tuple[date, date]] = []
    ym_weights: list[float] = []
    y, m = w_start.year, w_start.month
    end_y, end_m = w_end.year, w_end.month
    while (y, m) <= (end_y, end_m):
        w = float(curve.get(str(m), 0.0))
        if w > 0:
            first_valid = max(date(y, m, 1), w_start)
            last_valid = min(_safe_date(y, m, 28), w_end)
            if first_valid <= last_valid:
                ym_candidates.append((first_valid, last_valid))
                ym_weights.append(w)
        m += 1
        if m == 13:
            m = 1
            y += 1
    if not ym_candidates:
        # No configured month falls within the clipped window; fall back to
        # uniform placement across the whole window rather than dropping the
        # dose (an epoch was picked so the patient IS being vaccinated).
        span = (w_end - w_start).days
        offset = int(rng.integers(0, span + 1)) if span > 0 else 0
        return date.fromordinal(w_start.toordinal() + offset)
    total = sum(ym_weights)
    probs = [w / total for w in ym_weights]
    idx = int(rng.choice(len(ym_candidates), p=probs))
    first_valid, last_valid = ym_candidates[idx]
    day = int(rng.integers(first_valid.day, last_valid.day + 1))
    return date(first_valid.year, first_valid.month, day)


# A one-time vaccine is placed no later than this many days after the start of
# the records, or a year after the patient becomes eligible when that is later.
# The bound does not move with the end date, so the dose stays where it is.
_ONCE_PLACEMENT_DAYS = 730


def licensed_from(vaccine: dict, dob: date | None) -> date | None:
    """The first day a dose of ``vaccine`` may be given to a patient born on
    ``dob`` (Issue #2979): the schedule's ``min_age_days`` licensure floor
    (influenza: 6 months), checked on the dose date. ``None`` when the
    vaccine has no floor or the birth date is unknown."""
    days = vaccine.get("min_age_days")
    if days is None or dob is None:
        return None
    return date.fromordinal(dob.toordinal() + int(days))


def is_licensed_on(vaccine: dict, dob: date | None, on: date) -> bool:
    """Whether a dose of ``vaccine`` may be given on ``on`` (``licensed_from``)."""
    floor = licensed_from(vaccine, dob)
    return floor is None or on >= floor


def licensed_from_by_cvx(schedule: dict, dob: date | None) -> dict[str, date]:
    """CVX (the entry's and its products') → ``licensed_from`` for each
    schedule entry with a licensure floor."""
    out: dict[str, date] = {}
    for v in schedule.values():
        floor = licensed_from(v, dob)
        if floor is None:
            continue
        for cvx in {str(v["cvx"])} | {str(p["cvx"]) for p in v.get("products") or []}:
            out[cvx] = max(out.get(cvx, floor), floor)
    return out


class DoseInterval(NamedTuple):
    """Interval rule of one pediatric series dose (Issues #3001 / #3006): at
    least ``min_days`` (and, when set, at most ``max_days``) after dose
    ``after_dose`` of the same series."""

    after_dose: int
    min_days: int
    max_days: int | None = None


def dose_intervals_by_cvx(schedule: dict) -> dict[str, dict[int, DoseInterval]]:
    """CVX (the entry's and its products') → ``{dose_number: DoseInterval}``
    of each pediatric series dose that declares ``min_interval_days`` (and
    optionally ``max_interval_days``). The interval counts from the previous
    dose unless the dose names ``min_interval_after_dose``."""
    out: dict[str, dict[int, DoseInterval]] = {}
    for v in schedule.values():
        if v.get("frequency") != "pediatric_series":
            continue
        rules: dict[int, DoseInterval] = {}
        for dose in v.get("doses") or []:
            rule = _dose_interval(dose)
            if rule is not None:
                rules[int(dose["dose_number"])] = rule
        if not rules:
            continue
        for cvx in {str(v["cvx"])} | {str(p["cvx"]) for p in v.get("products") or []}:
            out.setdefault(cvx, {}).update(rules)
    # Issue #3684: the first-season flu pair keeps its interval when the
    # enricher moves the doses to visits.
    for v in schedule.values():
        rule = v.get("first_season_second_dose")
        if v.get("frequency") == "annual" and rule:
            for cvx in {str(v["cvx"])} | {str(p["cvx"]) for p in v.get("products") or []}:
                out.setdefault(cvx, {})[2] = DoseInterval(1, int(rule["min_interval_days"]))
    return out


def dose_windows_by_cvx(schedule: dict) -> dict[str, dict[int, tuple[int, int]]]:
    """CVX (the entry's and its products') → ``{dose_number: (min_age_days,
    max_age_days)}`` of each pediatric series dose (Issue #3567)."""
    out: dict[str, dict[int, tuple[int, int]]] = {}
    for v in schedule.values():
        if v.get("frequency") != "pediatric_series":
            continue
        windows = {
            int(d["dose_number"]): (int(d["min_age_days"]), int(d["max_age_days"]))
            for d in v.get("doses") or []
            if d.get("dose_number") is not None
        }
        for cvx in {str(v["cvx"])} | {str(p["cvx"]) for p in v.get("products") or []}:
            out.setdefault(cvx, {}).update(windows)
    return out


def _dose_interval(dose: dict) -> DoseInterval | None:
    if dose.get("min_interval_days") is None:
        return None
    number = int(dose["dose_number"])
    top = dose.get("max_interval_days")
    return DoseInterval(
        int(dose.get("min_interval_after_dose", number - 1)),
        int(dose["min_interval_days"]),
        None if top is None else int(top),
    )


def series_allows(imm: Any, day: date, imm_recs: list, intervals: dict[int, DoseInterval] | None) -> bool:
    """Whether ``imm`` may be given on ``day`` beside the other completed
    doses of its vaccine in ``imm_recs`` (Issues #3001 / #3006): never two
    doses of one vaccine on one day, the series in dose order, and each
    interval rule kept — from the earlier dose it counts from, and from this
    dose to a later one."""
    cvx = str(_get(imm, "vaccine_cvx", "") or "")
    number = _get(imm, "dose_number", None)
    dates: dict[int, date] = {}
    for other in imm_recs:
        if other is imm or str(_get(other, "vaccine_cvx", "") or "") != cvx:
            continue
        if str(_get(other, "status", "completed") or "completed") != "completed":
            continue
        occ = _get(other, "occurrence_date", None)
        if not isinstance(occ, date):
            continue
        if occ == day:
            return False
        other_number = _get(other, "dose_number", None)
        if number is None or other_number is None:
            continue
        if (other_number < number) != (occ < day):
            return False
        dates[int(other_number)] = occ
    if number is None or not intervals:
        return True
    own = intervals.get(int(number))
    if own is not None and own.after_dose in dates and not _is_within(day, dates[own.after_dose], own):
        return False
    for later, rule in intervals.items():
        if rule.after_dose == number and later in dates and not _is_within(dates[later], day, rule):
            return False
    return True


def _is_within(day: date, ref: date, rule: DoseInterval) -> bool:
    gap = (day - ref).days
    return gap >= rule.min_days and (rule.max_days is None or gap <= rule.max_days)


def is_flu_vaccine_licensed_on(country: str, dob: date | None, on: date) -> bool:
    """Whether some annual (flu) vaccine of ``country``'s schedule may be
    given on ``on`` to a patient born on ``dob`` (Issue #2979). ``True``
    for a schedule that models no annual vaccine."""
    annual = [v for v in load_schedule(country).values() if v.get("frequency") == "annual"]
    return not annual or any(is_licensed_on(v, dob, on) for v in annual)


def _first_licensed_season_day(
    seasonal_dist: dict[str, float], season_yr: int, floor: date, as_of: date
) -> date | None:
    """The first configured month start of the ``season_yr`` flu season on
    or after ``floor`` (and not after ``as_of``), else ``None``. Draws nothing."""
    days = sorted(
        date(season_yr if int(m) >= _SEASON_ANCHOR_MONTH else season_yr + 1, int(m), 1) for m in seasonal_dist
    )
    return next((d for d in days if floor <= d <= as_of), None)


def seasonal_flu_coverage(country: str, age: int, sex: str) -> float | None:
    """Per-season flu vaccination rate for a person of ``age`` / ``sex``
    (Issue #2868): the schedule's ``annual`` vaccine coverage. ``None`` when
    the schedule models no seasonal flu vaccination at this age (the caller
    keeps its own default)."""
    rates = [
        _coverage(v.get("coverage_by_age_sex", {}), age, sex)
        for v in load_schedule(country).values()
        if v.get("frequency") == "annual" and int(v["min_age"]) <= age
    ]
    rates = [r for r in rates if r > 0]
    return max(rates) if rates else None


def product_cvx(vaccine: dict, on: date) -> str:
    """The CVX of the product of ``vaccine`` in use on ``on`` (Issue #2629).

    A schedule entry may list ``products`` with ``from`` / ``until`` dates
    (inclusive); the first one covering ``on`` wins, else the entry's ``cvx``.
    """
    for product in vaccine.get("products") or []:
        start = product.get("from")
        end = product.get("until")
        if (start is None or parse_schedule_date(str(start)) <= on) and (
            end is None or on <= parse_schedule_date(str(end))
        ):
            return str(product["cvx"])
    return str(vaccine["cvx"])


def _after_earlier_doses(occ: date, dose: dict, dose_num: int | None, given_on: dict[int, date]) -> date:
    """``occ`` moved, when needed, to keep the dose after the series' earlier
    doses (Issue #3001): at least ``min_interval_days`` after the dose it
    counts from (``min_interval_after_dose``, default the previous one),
    no later than ``max_interval_days`` after it when set (Issue #3006),
    and at least a day after every earlier dose."""
    if dose_num is None or not given_on:
        return occ
    earliest = max(given_on.values()) + timedelta(days=1)
    rule = _dose_interval(dose)
    if rule is not None and rule.after_dose in given_on:
        ref = given_on[rule.after_dose]
        earliest = max(earliest, ref + timedelta(days=rule.min_days))
        # Issue #3006: a dose with a maximum interval (JP Japanese
        # encephalitis 1期初回 2回目: 6-28 days) comes no later than it.
        if rule.max_days is not None:
            occ = min(occ, ref + timedelta(days=rule.max_days))
    return max(occ, earliest)


def schedule_for_birth(schedule: dict, dob: date | None) -> dict:
    """The schedule entries that apply to a patient born on ``dob``.

    An entry may carry ``birth_from`` / ``birth_until`` (inclusive birth
    dates): a routine vaccine replaced by another product for children born
    after a date (JP 4-valent DPT-IPV and Hib → 5-valent DPT-IPV-Hib, born
    from 2024-02-01) applies only to the birth cohort that gets it, so a
    child's series is not split between the two products. Unknown birth
    date: the schedule unchanged."""
    if dob is None:
        return schedule
    out = {}
    for name, v in schedule.items():
        lo, hi = v.get("birth_from"), v.get("birth_until")
        if lo is not None and dob < parse_schedule_date(str(lo)):
            continue
        if hi is not None and dob > parse_schedule_date(str(hi)):
            continue
        out[name] = v
    return out


def independent_dose_coverage(marginal: float, previous: float, if_previous_missed: float) -> float:
    """The probability of a dose that does not depend on the previous one
    (JP MR 第2期), for a child who received the previous dose (Issue #3301).

    The dose's marginal coverage splits into the previous dose's marginal
    ``previous`` times this threshold plus ``1 - previous`` times
    ``if_previous_missed`` (the rate for a child who missed the previous
    dose), so the share of children with the dose stays ``marginal``."""
    if previous <= 0:
        return min(1.0, marginal)
    return min(1.0, max(0.0, (marginal - (1.0 - previous) * if_previous_missed) / previous))


def conditional_dose_coverage(marginal: float, previous: float | None) -> float:
    """The probability of giving a series dose to a child who received the
    previous drawn dose (Issue #3288). ``coverage_by_sex`` stores each
    dose's marginal coverage (the national share of children with that
    dose); a dose is only drawn after the earlier ones were given, so its
    threshold is ``marginal / previous`` (``previous``: the marginal of the
    dose given last, ``None`` for the first drawn dose) and the share of
    children reaching dose k is its marginal coverage."""
    if previous is None:
        return marginal
    if previous <= 0:
        return 0.0
    return min(1.0, marginal / previous)


def _slot_streams(rng: np.random.Generator) -> Callable[[str], np.random.Generator]:
    """One stream per dose slot, from a single draw of ``rng`` (Issue #5163).

    The doses of a patient are drawn slot by slot (a season, a series dose, an
    interval step, a pregnancy), each from the stream of its own key, so how
    many slots fall before the end date changes no other slot's draws.
    """
    base = int(rng.integers(0, 2**32))

    def stream(key: str) -> np.random.Generator:
        return determinism.default_rng(derive_sub_seed(base, ENRICHER_SEED_OFFSETS["immunization"], key))

    return stream


def generate_immunizations(
    patient,
    schedule: dict,
    as_of: date,
    rng: np.random.Generator,
    nurse_ids: list[str] | None = None,
    record_start: date | None = None,
) -> list:
    """``generate_immunizations_for_country`` without a country: a flu dose keeps
    the first of its month (no clinic calendar to place it on)."""
    return generate_immunizations_for_country(None, patient, schedule, as_of, rng, nurse_ids, record_start)


def generate_immunizations_for_country(
    country: str | None,
    patient,
    schedule: dict,
    as_of: date,
    rng: np.random.Generator,
    nurse_ids: list[str] | None = None,
    record_start: date | None = None,
) -> list:
    """The patient's vaccine history up to ``as_of``. ``country`` gives the
    clinic calendar a flu dose is placed on (Issue #3683: a clinic day of its
    month, picked by sha256, no rng draw); ``None`` leaves it on the 1st.

    ``as_of`` only cuts the list (Issue #5163): the doses on or before a day are
    the same for every later ``as_of``. Every dose slot draws from its own
    stream (``_slot_streams``), and what depends on a reference date (the
    ``history_years`` retention window, the age a one-time vaccine's coverage
    is read at and the span it is placed in) is measured from ``record_start``,
    the first day of the records. ``None`` takes ``as_of`` for it."""
    from clinosim.types.encounter import ImmunizationRecord

    dob = getattr(patient, "date_of_birth", None)
    base_age = int(getattr(patient, "age", 0) or 0)
    sex = getattr(patient, "sex", "M") or "M"
    pid = getattr(patient, "patient_id", "") or ""
    # pick a stable "family nurse" per patient (nurses
    # administer routine vaccinations in JP practice).
    default_nurse = ""
    if nurse_ids:
        default_nurse = nurse_ids[sum(ord(c) for c in pid) % len(nurse_ids)]
    out: list = []
    anchor = record_start or as_of
    stream = _slot_streams(rng)
    # C1-19: a small share of vaccines are documented in
    # the EHR as declined by the patient / caregiver (FHIR status="not-done" +
    # statusReason "PATOBJ" patient objection). Real JP EHRs carry this ~1-3%
    # depending on vaccine — flu/pneumococcal in the elderly; HPV in
    # adolescents. Sampled per dose slot from the slot's stream.

    for _name, v in schedule_for_birth(schedule, dob).items():
        cvx = str(v["cvx"])
        min_age = int(v["min_age"])
        avail = parse_schedule_date(v["available_from"])
        freq = v["frequency"]
        # Issue #917: pediatric_series carries per-dose coverage
        # (coverage_by_sex) rather than the schedule-level
        # coverage_by_age_sex used by adult (annual / every_n_years / once)
        # branches. Fall back to an empty dict so the branch dispatch
        # below can supply its own coverage-lookup path.
        cov = v.get("coverage_by_age_sex", {})

        # earliest eligible date = max(availability, date patient reached min_age)
        reached_date: date | None
        if dob is not None:
            reached_date = _safe_date(dob.year + min_age, dob.month, dob.day)
        else:
            reached_date = date(anchor.year - (base_age - min_age), 1, 1) if base_age >= min_age else None
        if reached_date is None:
            continue
        start = max(avail, reached_date)
        # Optional EHR data-retention window: only keep the last `history_years`
        # of history (real EHRs don't carry decades of e.g. annual flu shots).
        history_years = v.get("history_years")
        if history_years is not None:
            lookback = _safe_date(anchor.year - int(history_years), anchor.month, anchor.day)
            start = max(start, lookback)
        if start > as_of:
            continue

        if freq == "annual":
            # Issue #921: prefer per-season seasonal_distribution (yaml-driven)
            # over a single fixed season_month. Iterate season anchor years
            # covering [start, as_of], where a "season year N" corresponds to
            # Oct(N)-Feb(N+1). start.year-1 handles patients whose eligibility
            # window opens in Jan/Feb of the year (they can still take the
            # tail end of the prior season). as_of.year+1 handles doses that
            # roll to Jan/Feb after the season anchor, then get filtered
            # against as_of by _sample_flu_month.
            seasonal_dist = v.get("seasonal_distribution") or {}
            default_month = int(v.get("season_month", 10))
            if seasonal_dist:
                season_years = range(start.year - 1, as_of.year + 1)
            else:
                season_years = range(start.year, as_of.year + 1)
            # Issue #2979: no dose before the licensure floor (influenza: 6
            # months). A season's month drawn before it moves to the
            # season's first month on or after it (none left: no record);
            # the draws stay as they were.
            floor = licensed_from(v, dob)
            for yr in season_years:
                slot = stream(f"{_name}|season|{yr}")
                if seasonal_dist:
                    occ = _sample_flu_month(seasonal_dist, yr, start, date.max, slot)
                    if occ is None:
                        continue
                else:
                    occ = date(yr, default_month, 1)
                    if occ < start:
                        continue
                age_at = _age_on(dob, occ, base_age)
                given_date: date | None = occ
                if floor is not None and occ < floor:
                    given_date = (
                        _first_licensed_season_day(seasonal_dist, yr, floor, date.max) if seasonal_dist else None
                    )
                # Issue #3683: the dose is given on a clinic day of its month, not on
                # the 1st (no rng draw: a sha256 pick keyed by patient and season).
                if given_date is not None:
                    given_date = _flu_clinic_day(
                        given_date, max(start, floor or start), date.max, country, pid, cvx, yr
                    )
                if slot.random() < _coverage(cov, age_at, sex):
                    if given_date is not None:
                        out.append(
                            ImmunizationRecord(
                                vaccine_cvx=product_cvx(v, given_date),
                                occurrence_date=given_date,
                                administered_by=default_nurse,
                                lot_number=synthetic_lot_number(cvx, given_date),
                            )
                        )
                elif _sample_declined(slot, _coverage(cov, age_at, sex)) and given_date is not None:
                    out.append(
                        ImmunizationRecord(
                            vaccine_cvx=product_cvx(v, given_date),
                            occurrence_date=given_date,
                            status="not-done",
                        )
                    )
        elif freq == "every_n_years":
            interval = int(v.get("interval_years", 10))
            yr = start.year
            while _safe_date(yr, start.month, start.day) <= as_of:
                occ = _safe_date(yr, start.month, start.day)
                age_at = _age_on(dob, occ, base_age)
                slot = stream(f"{_name}|year|{yr}")
                if slot.random() < _coverage(cov, age_at, sex):
                    out.append(
                        ImmunizationRecord(
                            vaccine_cvx=product_cvx(v, occ),
                            occurrence_date=occ,
                            administered_by=default_nurse,
                            lot_number=synthetic_lot_number(cvx, occ),
                        )
                    )
                elif _sample_declined(slot, _coverage(cov, age_at, sex)):
                    out.append(
                        ImmunizationRecord(
                            vaccine_cvx=product_cvx(v, occ),
                            occurrence_date=occ,
                            status="not-done",
                        )
                    )
                yr += interval
        elif freq == "pediatric_series":
            # Issue #917: pediatric routine series (BCG / DTaP-IPV / MR /
            # varicella / JE / Hib / PCV13 / HepB / rotavirus / mumps).
            # Each dose has an [min_age_days, max_age_days] window measured
            # from the patient's date_of_birth. The engine emits one dose
            # per entry when the window overlaps [start, as_of].
            #
            # The window-overlap test is done before any rng draw, so adult
            # patients (whose dob + max_age < start) draw nothing here.
            #
            # Issue #1248: dose N in a series can only be administered if
            # dose N-1 was administered. A missed dose 1 (coverage failure
            # or declined) discontinues the series — pre-fix per-dose
            # independent draws produced dose-2-without-dose-1 records for
            # ~21 % of Japanese babies (v0.6.1 p=10k). Track series
            # discontinuation and skip subsequent draws when it fires; the
            # gate is checked before the rng draw.
            if dob is None:
                continue
            series_discontinued = False
            # Issue #3288: ``coverage_by_sex`` is each dose's marginal
            # coverage; the marginal of the dose given last (None before the
            # first drawn dose) turns it into the conditional threshold.
            given_cov: float | None = None
            given_on: dict[int, date] = {}  # dose number -> date given
            for dose in v.get("doses") or []:
                independent = bool(dose.get("independent_of_previous"))
                min_day = int(dose["min_age_days"])
                max_day = int(dose["max_age_days"])
                w_start = date.fromordinal(dob.toordinal() + min_day)
                w_end = date.fromordinal(dob.toordinal() + max_day)
                eff_start = max(w_start, start)
                eff_end = w_end
                if eff_start > eff_end:
                    # The dose window closed before the vaccine could be
                    # given to this patient.
                    continue
                if series_discontinued and independent:
                    # Issue #3301: the dose does not depend on the previous
                    # one (JP MR 第2期, one dose in the year before school
                    # for every child), so a child who missed the previous
                    # dose is still offered it, at a lower rate. Drawn from
                    # a sub-RNG seeded by the child and the dose (the
                    # stream is not touched); recorded under its schedule
                    # position (the 第2期 dose), nothing charted when not given.
                    snapped = _snap_dose_date_to_well_child(dob, min_day, max_day, pid)
                    occ = max(eff_start, min(eff_end, snapped))
                    dose_num = int(dose.get("dose_number", 0)) or None
                    missed_rate = float(dose.get("coverage_if_previous_missed", 0.0))
                    if _unit_hash(pid, cvx, dose_num, "previous-missed") < missed_rate:
                        if dose_num is not None:
                            given_on[dose_num] = occ
                        out.append(
                            ImmunizationRecord(
                                vaccine_cvx=product_cvx(v, occ),
                                occurrence_date=occ,
                                administered_by=default_nurse,
                                lot_number=synthetic_lot_number(cvx, occ),
                                dose_number=dose_num,
                            )
                        )
                    continue
                if series_discontinued:
                    # A prior dose in this series was missed / declined.
                    # Skip — the real-world sequel is
                    # simply no visit; no chart entry (a per-dose "not-done"
                    # would fabricate a documented refusal event).
                    continue
                # Issue #1771: the dose date snaps to the canonical well-child
                # anchor so all co-administered CVXs at the same anchor age
                # bundle onto one date.
                snapped = _snap_dose_date_to_well_child(dob, min_day, max_day, pid)
                # Clamp into the effective window (the vaccine's start may
                # tighten the yaml window).
                occ = max(eff_start, min(eff_end, snapped))
                dose_num = int(dose.get("dose_number", 0)) or None
                # Issue #3001: a dose comes after the earlier ones by the
                # series' minimum interval — the clamp to the vaccine's start
                # (``available_from``) put two doses on one day.
                occ = _after_earlier_doses(occ, dose, dose_num, given_on)
                age_at = _age_on(dob, occ, base_age)
                cov = dose.get("coverage_by_sex") or {}
                cov_val = float(cov.get(sex, next(iter(cov.values()), 0.0))) if cov else 0.0
                if independent and given_cov is not None:
                    threshold = independent_dose_coverage(
                        cov_val, given_cov, float(dose.get("coverage_if_previous_missed", 0.0))
                    )
                else:
                    threshold = conditional_dose_coverage(cov_val, given_cov)
                slot = stream(f"{_name}|dose|{dose_num or min_day}")
                if slot.random() < threshold:
                    given_cov = cov_val
                    if dose_num is not None:
                        given_on[dose_num] = occ
                    out.append(
                        ImmunizationRecord(
                            vaccine_cvx=product_cvx(v, occ),
                            occurrence_date=occ,
                            administered_by=default_nurse,
                            lot_number=synthetic_lot_number(cvx, occ),
                            dose_number=dose_num,
                        )
                    )
                elif slot.random() < IMMUNIZATION_NOT_DONE_RECORDING_RATE:
                    out.append(
                        ImmunizationRecord(
                            vaccine_cvx=product_cvx(v, occ),
                            occurrence_date=occ,
                            status="not-done",
                            dose_number=dose_num,
                        )
                    )
                    series_discontinued = True
                else:
                    # Coverage failed AND no "not-done" record emitted —
                    # silent skip. Still discontinues the series (dose N
                    # requires dose N-1).
                    series_discontinued = True
                # age_at referenced for stability with adult branches; no-op here
                _ = age_at
        else:  # once
            reference = max(anchor, start)
            age_at = _age_on(dob, reference, base_age)
            span_end = max(anchor + timedelta(days=_ONCE_PLACEMENT_DAYS), start + timedelta(days=365))
            slot = stream(f"{_name}|once")
            if slot.random() < _coverage(cov, age_at, sex):
                # Issue #921: prefer wave_epochs (real-world timeline of the
                # program) over a uniform draw across the whole span. Falls
                # back to uniform when yaml declares no epochs (e.g. PPSV23).
                wave_epochs = v.get("wave_epochs")
                if wave_epochs:
                    occ = _sample_wave_epoch_date(wave_epochs, start, span_end, age_at, slot)
                    if occ is None:
                        continue
                else:
                    # place once at a deterministic point within [start, span_end]
                    span = (span_end - start).days
                    offset = int(slot.integers(0, span + 1)) if span > 0 else 0
                    occ = date.fromordinal(start.toordinal() + offset)
                out.append(
                    ImmunizationRecord(
                        vaccine_cvx=product_cvx(v, occ),
                        occurrence_date=occ,
                        administered_by=default_nurse,
                        lot_number=synthetic_lot_number(cvx, occ),
                    )
                )
            elif slot.random() < IMMUNIZATION_NOT_DONE_RECORDING_RATE:
                # Issue #2207: a one-time vaccine can be declined too; the
                # refusal is charted at a uniform point of the eligible span.
                span = (span_end - start).days
                offset = int(slot.integers(0, span + 1)) if span > 0 else 0
                declined_on = date.fromordinal(start.toordinal() + offset)
                # Issue #2868: never a refusal of a vaccine the patient is
                # not eligible for.
                if _coverage(cov, age_at, sex) > 0:
                    out.append(
                        ImmunizationRecord(
                            vaccine_cvx=product_cvx(v, declined_on),
                            occurrence_date=declined_on,
                            status="not-done",
                        )
                    )

    out = [r for r in out if r.occurrence_date <= as_of]
    out.sort(key=lambda r: r.occurrence_date)
    return out


# ---------------------------------------------------------------------------
# Pregnancy-triggered Tdap — Issue #1283
# ---------------------------------------------------------------------------

# ACIP recommends one dose of Tdap (CVX 115) during each pregnancy at
# 27-36 weeks gestation to boost maternal antibodies for the newborn's
# passive pertussis protection. Real-world US coverage for insured
# pregnancies is ~70-80 % (CDC Pregnancy Risk Assessment Monitoring
# System, ACOG-tracked). Locale-invariant biology, but the universal
# recommendation is US-specific (JP has no equivalent public-health
# mandate for routine maternal pertussis boosters).
_MATERNAL_TDAP_CVX: str = "115"
_MATERNAL_TDAP_COVERAGE_US: float = 0.78
_MATERNAL_TDAP_GA_MIN_DAYS: int = 189  # 27 completed weeks
_MATERNAL_TDAP_GA_MAX_DAYS: int = 258  # 36+6 completed weeks


def generate_pregnancy_tdap(
    patient,
    as_of: date,
    rng: np.random.Generator,
    country: str,
    default_nurse: str = "",
) -> list:
    """Return maternal-Tdap `ImmunizationRecord`s for each pregnancy on
    the patient whose 27-36-week gestational window has opened by ``as_of``.

    Draws one number from ``rng`` and each pregnancy then from its own
    stream (``_slot_streams``, keyed by the last menstrual period), so
    ``as_of`` only cuts the list (Issue #5163). Deterministic per patient /
    pregnancy period.

    Gated by the country profile feature ``maternal_tdap`` (on for the US;
    JP has no equivalent universal maternal pertussis-booster policy,
    Issue #1283).

    Returns ``[]`` when the patient carries no pregnancy state periods or
    the country has the feature off; a country without a profile raises.
    """
    from clinosim.types.encounter import ImmunizationRecord

    if not country_profile(country).has_feature("maternal_tdap"):
        return []
    state_periods = getattr(patient, "state_periods", None) or []
    if not state_periods:
        return []
    out: list = []
    stream = _slot_streams(rng)
    for period in state_periods:
        if getattr(period, "state_type", "") != "pregnancy":
            continue
        meta = getattr(period, "metadata", {}) or {}
        lmp = meta.get("lmp")
        if not isinstance(lmp, date):
            continue
        # Skip aborted / miscarried periods — no term-window Tdap window opens.
        if getattr(period, "outcome", "") == "aborted":
            continue
        # 27-36 week window measured from LMP.
        win_start = date.fromordinal(lmp.toordinal() + _MATERNAL_TDAP_GA_MIN_DAYS)
        win_end = date.fromordinal(lmp.toordinal() + _MATERNAL_TDAP_GA_MAX_DAYS)
        if win_start > as_of:
            continue
        slot = stream(f"maternal-tdap|{lmp.isoformat()}")
        if slot.random() < _MATERNAL_TDAP_COVERAGE_US:
            span = (win_end - win_start).days
            offset = int(slot.integers(0, span + 1))
            occ = date.fromordinal(win_start.toordinal() + offset)
            out.append(
                ImmunizationRecord(
                    vaccine_cvx=_MATERNAL_TDAP_CVX,
                    occurrence_date=occ,
                    administered_by=default_nurse,
                    lot_number=synthetic_lot_number(_MATERNAL_TDAP_CVX, occ),
                )
            )
        elif slot.random() < IMMUNIZATION_NOT_DONE_RECORDING_RATE:
            # Small share documents the visit-side refusal / contraindication.
            span = (win_end - win_start).days
            offset = int(slot.integers(0, span + 1))
            occ = date.fromordinal(win_start.toordinal() + offset)
            out.append(
                ImmunizationRecord(
                    vaccine_cvx=_MATERNAL_TDAP_CVX,
                    occurrence_date=occ,
                    status="not-done",
                )
            )
    return [r for r in out if r.occurrence_date <= as_of]
