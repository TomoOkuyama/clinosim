"""The day loop decides discharge over the list of named criteria (Issue #4142).

A new discharge criterion is a new entry in ``clinical_course.discharge_criteria.DISCHARGE_CRITERIA``,
not a new branch in ``_run_daily_loop``: an entry added to the list is honoured by the loop both when
it blocks an early release and when it keeps the patient at the ceiling. The harness is the one of
the characterization table (every phase pinned, no random course).
"""

from __future__ import annotations

import pytest

from clinosim.modules.clinical_course.discharge_criteria import DISCHARGE_CRITERIA, DischargeCriterion
from clinosim.simulator import daily_loop
from tests.unit.simulator.test_discharge_decision_characterization import TARGET_LOS, Case, _expected, _observe

pytestmark = pytest.mark.unit

_READY_US = Case("us", True, TARGET_LOS + 4, "ready")


def _with(monkeypatch: pytest.MonkeyPatch, criterion: DischargeCriterion) -> None:
    monkeypatch.setattr(daily_loop, "DISCHARGE_CRITERIA", (*DISCHARGE_CRITERIA, criterion))


def test_the_harness_releases_a_ready_patient_early(monkeypatch: pytest.MonkeyPatch) -> None:
    observed = _observe(monkeypatch, _READY_US)
    assert observed == _expected(_READY_US)
    assert observed.actual_los < TARGET_LOS


def test_an_added_criterion_that_blocks_release_holds_the_patient_to_the_ceiling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _with(monkeypatch, DischargeCriterion("always_blocks", lambda inputs: True, lambda inputs, ceiling: False))
    observed = _observe(monkeypatch, _READY_US)
    assert (observed.actual_los, observed.ceiling_extensions) == (TARGET_LOS, 0)


def test_an_added_criterion_that_keeps_at_the_ceiling_extends_the_stay(monkeypatch: pytest.MonkeyPatch) -> None:
    keep_until = TARGET_LOS + 3
    _with(
        monkeypatch,
        DischargeCriterion("keeps_three_days", lambda inputs: True, lambda inputs, ceiling: ceiling < keep_until),
    )
    observed = _observe(monkeypatch, _READY_US)
    assert (observed.actual_los, observed.ceiling_extensions) == (keep_until, 3)
