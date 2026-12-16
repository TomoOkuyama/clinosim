"""Issue #4951: the Cabinet Office list of national holidays is bundled as the Office published it, and clinosim writes
no copy of its dates.

``clinosim/codes/upstream/syukujitsu.csv`` is read through ``clinosim.codes.upstream``; the Japanese clinic calendar
holds clinosim's own rules (Sunday, the year-end break) and names the source, with no holiday date.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from clinosim.codes import upstream
from clinosim.datafiles import load_data_yaml
from clinosim.locale import clinic_calendar

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]
_SOURCE = "cao-national-holidays"


def test_the_file_is_read_as_published() -> None:
    """The file stays Shift-JIS with CRLF line ends (the hash pins it) and is read without re-encoding."""
    raw = upstream.file_path(_SOURCE).read_bytes()
    assert b"\r\n" in raw and not raw.startswith(b"\xef\xbb\xbf")
    assert raw.decode("cp932").startswith("国民の祝日・休日月日,国民の祝日・休日名称")
    rows = upstream.table(_SOURCE)
    assert rows["2026/1/12"]["国民の祝日・休日名称"] == "成人の日"
    assert min(rows, key=lambda k: tuple(int(x) for x in k.split("/"))) == "1955/1/1"


def test_the_calendar_holds_no_holiday_date() -> None:
    """The JP calendar names the source and lists no holiday of its own."""
    cal = load_data_yaml(_ROOT / "clinosim/locale/jp/clinic_calendar.yaml")
    assert cal["holidays_source"] == _SOURCE
    assert "holidays" not in cal


def test_clinic_days_follow_the_published_dates() -> None:
    """A holiday of the file closes the clinic, a substitute holiday too, and the day after is open."""
    assert not clinic_calendar.is_clinic_day(date(2026, 1, 12), "jp")  # 成人の日
    assert not clinic_calendar.is_clinic_day(date(2026, 5, 6), "jp")  # 休日 (substitute)
    assert clinic_calendar.is_clinic_day(date(2026, 1, 13), "jp")
    assert not clinic_calendar.is_clinic_day(date(1990, 4, 29), "jp")  # a year the file lists before 2000
    assert clinic_calendar.is_clinic_day(date(2028, 1, 12), "jp")  # a year beyond the file: Sundays and year-end only


def test_the_file_is_parsed_once() -> None:
    """Every year of the calendar comes from one parse of the file."""
    upstream.clear_cache()
    clinic_calendar._published_holidays.cache_clear()
    for year in (2024, 2025, 2026):
        clinic_calendar._holidays.cache_clear()
        clinic_calendar.is_clinic_day(date(year, 3, 1), "jp")
    assert upstream.parse_count(_SOURCE) == 1
    upstream.clear_cache()
    clinic_calendar._published_holidays.cache_clear()
