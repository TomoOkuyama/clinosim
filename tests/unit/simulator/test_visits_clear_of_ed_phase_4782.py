"""Issue #4782: a patient admitted through the ED is in the stay from the ED arrival, so no visit runs then."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from clinosim.codes.hl7_encounter import AdmitSource
from clinosim.modules.triage.engine import admitted_ed_stay
from clinosim.simulator._dispatch import InpatientStayIndex
from clinosim.simulator.dialysis_visits import session_overlaps_stay
from clinosim.simulator.phases._healthcare_calendar import visit_time_outside_stays
from tests.unit.simulator.test_no_visit_during_stay_2996 import _stay as _stay_of

pytestmark = pytest.mark.unit

_ADM = datetime(2026, 1, 28, 16, 50)
_DC = datetime(2026, 2, 1, 11, 0)


def _stays(source: AdmitSource) -> list:
    return [_stay_of("P1", _ADM, _DC, source)]


def test_the_ed_phase_of_a_via_ed_stay_is_in_the_stay() -> None:
    records = _stays(AdmitSource.EMD)
    idx = InpatientStayIndex()
    arrival = _ADM - admitted_ed_stay()
    assert idx.active_at(records, "P1", arrival) is records[0]
    assert idx.active_at(records, "P1", arrival - timedelta(minutes=1)) is None
    assert idx.active_at(records, "P2", arrival) is None


def test_a_direct_admission_starts_at_the_admission() -> None:
    records = _stays(AdmitSource.OUTP)
    assert InpatientStayIndex().active_at(records, "P1", _ADM - timedelta(minutes=30)) is None


def test_a_dialysis_session_that_reaches_the_ed_phase_is_replaced_by_the_stay() -> None:
    # session 10:13, up to 4 h: the observed pair, the ED arrival falls inside it
    records = _stays(AdmitSource.EMD)
    start = datetime(2026, 1, 28, 10, 13)
    assert session_overlaps_stay(InpatientStayIndex(), records, "P1", start, "JP")


def test_a_clinic_visit_in_the_ed_phase_moves_past_the_stay() -> None:
    records = _stays(AdmitSource.EMD)
    when = datetime(2026, 1, 28, 15, 0)
    moved = visit_time_outside_stays(InpatientStayIndex(), records, "P1", when)
    assert moved == datetime(2026, 2, 2, 15, 0)
