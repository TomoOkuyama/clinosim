"""Parses and matches the age-band keys ("18-49" means ages 18 to 49 inclusive, "85+" means 85 and
older) of the YAML tables that give age-dependent values, and reads the pediatric age cut-off. It
decides which age-specific value, such as a prevalence or a dose, a patient receives in the
generated data.

The helpers replace separate age-band parsers in several modules (Issue #2516).

Data tables key age-dependent values by inclusive age bands: ``"18-49"``
covers ages 18 to 49 and ``"85+"`` covers 85 and older. These helpers are
the one parser and matcher for such keys; each caller states what a table
with no matching band yields.

Like ``clinosim.countries``, this module imports nothing from clinosim but
the data-file reader (``clinosim.datafiles``, itself import-free), so any
layer can use it.

It also holds the one pediatric cut-off (Issue #4505): where a patient stops
being a child is read from ``clinosim/config/pediatric_cutoff.yaml`` through
:func:`pediatric_upper_age_years` and :func:`pediatric_upper_age_months`.
Legal adulthood is a separate concept and is not read from here.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import Any, TypeVar, overload

from clinosim.datafiles import load_data_yaml
from clinosim.timeutil import parse_iso_date

__all__ = [
    "age_band_covers",
    "age_in_years",
    "find_age_band",
    "find_age_band_or_last",
    "lookup_age_band",
    "parse_age_band",
    "parse_closed_age_band",
    "pediatric_upper_age_months",
    "pediatric_upper_age_years",
]

_K = TypeVar("_K")
_V = TypeVar("_V")
_D = TypeVar("_D")


def parse_age_band(key: object) -> tuple[int, int | None]:
    """``"18-49"`` -> ``(18, 49)``; ``"85+"`` -> ``(85, None)``.

    Raises ``ValueError`` for any other shape.
    """
    raw = str(key).strip()
    if raw.endswith("+"):
        return int(raw[:-1]), None
    lo, hi = raw.split("-")
    return int(lo), int(hi)


def parse_closed_age_band(key: object) -> tuple[int, int]:
    """Like :func:`parse_age_band` for tables whose bands must be closed."""
    lo, hi = parse_age_band(key)
    if hi is None:
        raise ValueError(f"age band {key!r} must be closed ('lo-hi')")
    return lo, hi


def age_band_covers(key: object, age: int) -> bool:
    """Whether the band ``key`` covers ``age`` (``ValueError`` if malformed)."""
    lo, hi = parse_age_band(key)
    return lo <= age and (hi is None or age <= hi)


def find_age_band(keys: Iterable[_K], age: int, *, skip_malformed: bool = False) -> _K | None:
    """The first key whose band covers ``age``, or None.

    A malformed key raises ``ValueError`` unless ``skip_malformed`` is set.
    """
    for key in keys:
        try:
            covers = age_band_covers(key, age)
        except ValueError:
            if skip_malformed:
                continue
            raise
        if covers:
            return key
    return None


def find_age_band_or_last(keys: Sequence[_K], age: int) -> _K:
    """The first key whose band covers ``age``, else the last key.

    For tables whose last band is the catch-all for ages no band covers.
    ``keys`` must be non-empty; a malformed key raises ``ValueError``.
    """
    band = find_age_band(keys, age)
    return band if band is not None else keys[-1]


def lookup_age_band(
    table: Mapping[_K, _V] | None,
    age: int,
    default: _D,
    *,
    skip_malformed: bool = False,
) -> _V | _D:
    """The value of the first band in ``table`` covering ``age``, else ``default``."""
    if not table:
        return default
    key = find_age_band(table, age, skip_malformed=skip_malformed)
    return default if key is None else table[key]


@overload
def age_in_years(dob: date | datetime, at: date | datetime) -> int: ...


@overload
def age_in_years(dob: date | datetime | str | None, at: date | datetime | str | None) -> int | None: ...


def age_in_years(dob: date | datetime | str | None, at: date | datetime | str | None) -> int | None:
    """Completed years of age on ``at`` (Issue #4504): the one entry point for
    "age on a date".

    Either date may be a ``date``, a ``datetime`` (its time of day is
    ignored) or an ISO string (a ``Z`` suffix is accepted). ``None`` when
    either date is unknown or unparseable. A date before the date of birth
    gives a negative number: the caller states its own fallback for that and
    for a missing date of birth, and tests the result with ``is None`` (an age
    of 0 is a real age).
    """
    born, on = parse_iso_date(dob), parse_iso_date(at)
    if born is None or on is None:
        return None
    return on.year - born.year - ((on.month, on.day) < (born.month, born.day))


def age_on_or_stored(
    dob: date | datetime | str | None, at: date | datetime | str | None, stored_age: int | None
) -> int | None:
    """Age in completed years on ``at``, else the age stored on the patient (Issue #5040).

    The one helper for an output that prints an age at an event date: the age
    comes from the date of birth and the event date, and the stored age (fixed
    when the population was built) is used only when either date is unknown or
    the event precedes the birth. ``None`` when there is no stored age either.
    """
    years = age_in_years(dob, at)
    if years is None or years < 0:
        return stored_age
    return years


_PEDIATRIC_CUTOFF_PATH = Path(__file__).resolve().parent / "config" / "pediatric_cutoff.yaml"


def _load_pediatric_cutoff() -> dict[str, Any]:
    return load_data_yaml(_PEDIATRIC_CUTOFF_PATH)


@cache
def pediatric_upper_age_years() -> int:
    """Age in completed years from which a patient is an adult: a child is
    strictly below it (Issue #4505). The one pediatric cut-off, read from
    ``config/pediatric_cutoff.yaml``; legal adulthood is separate."""
    value = _load_pediatric_cutoff()["pediatric_upper_age_years"]
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{_PEDIATRIC_CUTOFF_PATH}: pediatric_upper_age_years must be a positive int, not {value!r}")
    return value


def pediatric_upper_age_months() -> int:
    """:func:`pediatric_upper_age_years` in months: a child is strictly below it."""
    return pediatric_upper_age_years() * 12
