"""``age_bands.age_in_years``: completed years on a date, and the guard that
no other module spells out the birthday-adjusted subtraction (Issue #4504)."""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

import pytest

from clinosim.age_bands import age_in_years

_PKG = Path(__file__).resolve().parents[2] / "clinosim"


def test_birthday_today_counts_the_new_year() -> None:
    assert age_in_years(date(1990, 6, 15), date(2020, 6, 15)) == 30


def test_day_before_birthday_does_not() -> None:
    assert age_in_years(date(1990, 6, 15), date(2020, 6, 14)) == 29


def test_month_earlier_but_later_day_is_not_yet_a_year() -> None:
    assert age_in_years(date(1990, 6, 30), date(2020, 7, 1)) == 30
    assert age_in_years(date(1990, 6, 30), date(2020, 6, 29)) == 29


def test_leap_day_birth() -> None:
    dob = date(2000, 2, 29)
    assert age_in_years(dob, date(2001, 2, 28)) == 0
    assert age_in_years(dob, date(2001, 3, 1)) == 1
    assert age_in_years(dob, date(2004, 2, 28)) == 3
    assert age_in_years(dob, date(2004, 2, 29)) == 4


def test_same_day_is_zero() -> None:
    assert age_in_years(date(2025, 1, 1), date(2025, 1, 1)) == 0


def test_datetime_and_date_agree_and_time_of_day_is_ignored() -> None:
    dob = date(1990, 6, 15)
    assert age_in_years(dob, datetime(2020, 6, 15, 0, 0)) == 30
    assert age_in_years(dob, datetime(2020, 6, 14, 23, 59)) == 29
    assert age_in_years(datetime(1990, 6, 15, 23, 0), date(2020, 6, 15)) == 30


def test_iso_strings_including_z_suffix() -> None:
    assert age_in_years("1990-06-15", "2020-06-15") == 30
    assert age_in_years("1990-06-15T10:00:00Z", "2020-06-14T23:00:00Z") == 29
    assert age_in_years("1990-06-15", date(2020, 6, 15)) == 30


@pytest.mark.parametrize(
    ("dob", "at"),
    [
        (None, date(2020, 1, 1)),
        (date(1990, 1, 1), None),
        (None, None),
        ("", date(2020, 1, 1)),
        ("garbage", "2020-01-01"),
    ],
)
def test_unknown_date_is_none(dob: object, at: object) -> None:
    assert age_in_years(dob, at) is None  # type: ignore[call-overload]


def test_an_age_of_zero_is_not_none() -> None:
    age = age_in_years(date(2025, 3, 1), date(2025, 6, 1))
    assert age == 0 and age is not None


def test_a_date_before_birth_is_negative_so_callers_decide() -> None:
    assert age_in_years(date(2020, 6, 15), date(2019, 6, 14)) == -2


def test_no_ad_hoc_completed_years_computation() -> None:
    """The birthday-adjusted year subtraction is written only in age_bands.py."""
    pattern = re.compile(r"\(\s*\w+(?:\.\w+)*\.month\s*,\s*\w+(?:\.\w+)*\.day\s*\)\s*<\s*\(\s*\w+(?:\.\w+)*\.month\s*,")
    offenders = [
        f"{p.relative_to(_PKG)}:{i}"
        for p in sorted(_PKG.rglob("*.py"))
        if p.name != "age_bands.py"
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if pattern.search(line)
    ]
    assert not offenders, offenders
