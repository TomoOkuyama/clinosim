"""The ventricular rate course is owned by ``observation`` (Issue #4002).

The presenting rate of an ED arrival and the rate of a stay over time are read by
the triage module and by the simulator, so they live in the observation module
and must import without the simulator.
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

from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.observation import ventricular_rate

spec = load_disease_protocol("atrial_fibrillation_rvr").ventricular_rate
assert spec is not None
assert ventricular_rate.presenting_ventricular_rate(spec, "moderate", "ENC-1") > 100
assert ventricular_rate.first_rate_control_dose(spec, []) is None
leaked = sorted(m for m in sys.modules if m == "clinosim.simulator" or m.startswith("clinosim.simulator."))
assert not leaked, leaked
"""


def test_ventricular_rate_imports_from_the_observation_module_without_the_simulator() -> None:
    result = subprocess.run(
        [sys.executable, "-c", _PROBE.format(root=str(_REPO_ROOT))],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_the_simulator_no_longer_holds_the_ventricular_rate_course() -> None:
    assert not (_REPO_ROOT / "clinosim" / "simulator" / "ventricular_rate.py").exists()
