"""The ED phase of a via-ED admission is derived in one place (Issue #4137).

``ed_phase_window(admission)`` returns the two instants ``(admission -
admitted_ed_stay(), admission)``; the comparison convention (closed or
half-open) is the caller's. ``admitted_ed_stay()`` itself is called only in
``triage/engine.py`` and in the files the follow-up issue migrates.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from clinosim.modules.triage.engine import admitted_ed_stay, ed_arrival, ed_phase_window

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[4]
# Files still computing the window themselves; the follow-up issue empties this set.
_ALLOWLIST = {
    "clinosim/modules/triage/engine.py",
    "clinosim/simulator/inpatient.py",
    "clinosim/modules/document/narrative/renderers/section_builders/ed_note.py",
}
_CALL = re.compile(r"\badmitted_ed_stay\s*\(")


def test_window_is_arrival_to_admission() -> None:
    adm = datetime(2026, 3, 1, 18, 0)
    assert ed_phase_window(adm) == (adm - admitted_ed_stay(), adm)
    assert ed_arrival(adm) == adm - admitted_ed_stay()
    assert ed_phase_window(adm)[0] < adm


def test_window_keeps_timezone() -> None:
    adm = datetime(2026, 3, 1, 18, 0, tzinfo=UTC)
    start, end = ed_phase_window(adm)
    assert end == adm and end.tzinfo is UTC and start.tzinfo is UTC
    assert end - start == timedelta(minutes=210)


def test_admitted_ed_stay_called_only_in_allowlisted_files() -> None:
    offenders = []
    for path in sorted((_ROOT / "clinosim").rglob("*.py")):
        rel = path.relative_to(_ROOT).as_posix()
        if rel in _ALLOWLIST:
            continue
        if _CALL.search(path.read_text(encoding="utf-8")):
            offenders.append(rel)
    assert not offenders, f"use triage.engine.ed_phase_window / ed_arrival instead of admitted_ed_stay(): {offenders}"
