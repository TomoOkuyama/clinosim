"""Resume equivalence with births before and after the first end, US (Issue #4764).

The check is ``check_births_on_both_sides`` in ``tests/support/resume_runs.py``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.resume_runs import check_births_on_both_sides


@pytest.mark.parametrize("country", ["US"])
def test_births_on_both_sides(country: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A default resume with births before and after the first end equals one run (Issue #4764)."""
    check_births_on_both_sides(country, tmp_path, monkeypatch)
