"""The organ-support code is owned by ``critical_care`` (Issue #3995).

The oxygen course, the ICU step-down and the airway, shock and ICU predicates
are read by the simulator (the daily loop, the terminal course, the vitals
pipeline) and by the device module's removal rule (Issue #4000), so they live in
the domain module and must import without the simulator.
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

from clinosim.modules.critical_care import escalation, icu_step_down, oxygen_course
from clinosim.types.clinical import PhysiologicalState

assert oxygen_course.load_oxygen_course_rules().flow_step_lpm
assert icu_step_down.load_icu_step_down_rules().min_icu_days
assert oxygen_course.OxygenCourse().state() == (False, None, "")
assert escalation.is_airway_escalation_needed(PhysiologicalState(consciousness_impairment=1.0))
assert not escalation.is_icu_escalation_needed(PhysiologicalState())
assert not escalation.is_in_shock(PhysiologicalState())
leaked = sorted(m for m in sys.modules if m == "clinosim.simulator" or m.startswith("clinosim.simulator."))
assert not leaked, leaked
"""


def test_critical_care_code_imports_from_the_module_without_the_simulator() -> None:
    result = subprocess.run(
        [sys.executable, "-c", _PROBE.format(root=str(_REPO_ROOT))],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_the_simulator_no_longer_holds_the_critical_care_code() -> None:
    simulator = _REPO_ROOT / "clinosim" / "simulator"
    for name in ("oxygen_course.py", "_oxygen_therapy_thresholds.py", "icu_step_down.py"):
        assert not (simulator / name).exists(), name
    for name in ("oxygen_course.yaml", "icu_step_down.yaml"):
        assert not (simulator / "reference_data" / name).exists(), name
    daily_loop = (simulator / "daily_loop.py").read_text(encoding="utf-8")
    for name in ("is_airway_escalation_needed", "is_in_shock", "is_icu_escalation_needed"):
        assert f"def {name}(" not in daily_loop, name
    thresholds = (simulator / "_daily_loop_thresholds.py").read_text(encoding="utf-8")
    for name in (
        "AIRWAY_CONSCIOUSNESS_MIN",
        "AIRWAY_OXYGENATION_MIN",
        "ICU_SHOCK_PERFUSION_MAX",
        "ICU_DISTRIBUTIVE_SHOCK_INFLAMMATION",
        "ICU_DISTRIBUTIVE_SHOCK_PERFUSION_MAX",
        "ICU_HIGH_FLOW_OXYGENATION",
    ):
        assert f"{name}:" not in thresholds, name
