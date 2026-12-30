"""The complication action decisions are owned by ``clinical_course`` (Issue #4145).

The pure decision functions of the actions a complication declares, and their
reference YAML, live in the domain module that owns complications, before the
action handlers move there. The module imports without the simulator, and the
simulator holds no copy or alias of it.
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

from clinosim.modules.clinical_course import complication_actions

assert complication_actions.load_complication_action_rules().order_hour == 13
assert complication_actions.canonical_action("start_antibiotics") == "start_antibiotic"
leaked = sorted(m for m in sys.modules if m == "clinosim.simulator" or m.startswith("clinosim.simulator."))
assert not leaked, leaked
"""


def test_complication_actions_import_from_clinical_course_without_the_simulator() -> None:
    result = subprocess.run(
        [sys.executable, "-c", _PROBE.format(root=str(_REPO_ROOT))],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_the_simulator_no_longer_holds_the_complication_actions() -> None:
    simulator = _REPO_ROOT / "clinosim" / "simulator"
    assert not (simulator / "complication_actions.py").exists()
    assert not (simulator / "reference_data" / "complication_actions.yaml").exists()
