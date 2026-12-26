"""No patient's output changes before its next change date unless one of its records does (Issue #5183).

The oracle (``tests.support.next_change_oracle``) resumes one run day by day, recomputes the whole output at each end
and compares it patient by patient. The population and the dates are small to keep the CI time small: an ordinary
week, a year end, the Japanese fiscal year end and a month end.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest

from tests.support.next_change_oracle import report, run_series


def _days(first: str, count: int) -> list[date]:
    return [date.fromisoformat(first) + timedelta(days=i) for i in range(count)]


#: The end dates: around 1 January, 31 March to 1 April, a month end and ordinary days.
_ENDS = [
    *_days("2024-12-30", 4),
    *_days("2025-03-30", 4),
    *_days("2025-05-30", 4),
    *_days("2025-06-10", 4),
]


@pytest.mark.parametrize(("country", "modules"), [("US", {}), ("JP", {"health_checkup": True})])
def test_no_output_changes_before_its_next_change_date(country: str, modules: dict[str, bool], tmp_path: Path) -> None:
    result = run_series(country, 100, date(2024, 10, 1), _ENDS, tmp_path, modules=modules)
    assert not result.misses, report(result)
    # The series must have exercised the property: outputs that changed with no new record, and patients due.
    assert result.changed > 0, report(result)
    assert result.due >= result.changed
