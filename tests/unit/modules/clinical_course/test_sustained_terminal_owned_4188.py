"""The sustained effects and the terminal course are owned by ``clinical_course`` (Issue #4188).

The sustained complication holds and the terminal course before an in-hospital
death live in the domain module that owns complications, and the per-reading
oxygen helpers they read live in ``critical_care`` (owner of the oxygen
course). The modules import without the simulator, and the simulator holds no
copy or alias of them.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import clinosim

_REPO_ROOT = Path(clinosim.__file__).resolve().parent.parent

_PROBE = """
import sys

sys.path.insert(0, {root!r})

from clinosim.modules.clinical_course import sustained_complication, terminal_course
from clinosim.modules.clinical_course._clinical_course_thresholds import TERMINAL_WINDOW_HOURS
from clinosim.modules.critical_care.oxygen_therapy import o2_for, o2_target, spo2_on_oxygen

assert callable(sustained_complication.start_holds) and callable(terminal_course.apply_terminal_course)
assert TERMINAL_WINDOW_HOURS == 12
assert o2_target("copd_exacerbation") == 88.0
leaked = sorted(m for m in sys.modules if m == "clinosim.simulator" or m.startswith("clinosim.simulator."))
assert not leaked, leaked
"""


def test_the_moved_modules_import_without_the_simulator() -> None:
    result = subprocess.run(
        [sys.executable, "-c", _PROBE.format(root=str(_REPO_ROOT))],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_the_simulator_keeps_no_copy() -> None:
    simulator = _REPO_ROOT / "clinosim" / "simulator"
    assert not (simulator / "sustained_complication.py").exists()
    assert not (simulator / "terminal_course.py").exists()
    thresholds = (simulator / "_daily_loop_thresholds.py").read_text(encoding="utf-8")
    assert "TERMINAL_" not in thresholds
    vitals = (simulator / "vitals_pipeline.py").read_text(encoding="utf-8")
    for name in ("def o2_target", "def _o2_for", "def o2_for", "def spo2_on_oxygen"):
        assert name not in vitals, name
