"""The ED arrival vital signs are owned by ``triage`` (Issue #4003).

The arrival vital-sign set of an ED patient is recorded by the triage enricher
and by the ED simulator, so ``ed_arrival_vitals`` and the ED pain and
vital-sign-offset constants live in the triage module and must import without
the simulator.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import clinosim

_REPO_ROOT = Path(clinosim.__file__).resolve().parent.parent

_PROBE = """
import sys
from datetime import date, datetime
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, {root!r})

from clinosim.modules.triage import _triage_thresholds
from clinosim.modules.triage.arrival_vitals import ed_arrival_vitals
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.patient import BaselineVitals

assert _triage_thresholds.ED_VITALS_OFFSET_MINUTES == 5
patient = SimpleNamespace(baseline_vitals=BaselineVitals(), date_of_birth=date(1970, 1, 1))
vitals = ed_arrival_vitals(PhysiologicalState(), patient, datetime(2026, 1, 1, 10, 0), np.random.default_rng(1))
assert vitals.consciousness_level == "A"
assert _triage_thresholds.MIN_ED_PAIN <= vitals.pain_score <= _triage_thresholds.MAX_ED_PAIN
leaked = sorted(m for m in sys.modules if m == "clinosim.simulator" or m.startswith("clinosim.simulator."))
assert not leaked, leaked
"""


def test_ed_arrival_vitals_import_from_the_triage_module_without_the_simulator() -> None:
    result = subprocess.run(
        [sys.executable, "-c", _PROBE.format(root=str(_REPO_ROOT))],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_the_simulator_no_longer_holds_the_ed_arrival_vitals_or_their_constants() -> None:
    from clinosim.simulator import _ed_thresholds, vitals_pipeline

    assert not hasattr(vitals_pipeline, "ed_arrival_vitals")
    for name in (
        "ED_PAIN_BASELINE",
        "ED_PAIN_INFLAMMATION_SCALE",
        "MAX_ED_PAIN",
        "MIN_ED_PAIN",
        "ED_PAIN_NOISE_STD",
        "ED_VITALS_OFFSET_MINUTES",
    ):
        assert not hasattr(_ed_thresholds, name), name
