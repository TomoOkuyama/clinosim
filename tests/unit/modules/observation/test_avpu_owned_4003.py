"""The AVPU inference is owned by ``observation`` (Issue #4003).

The consciousness level a vital-sign set records is inferred from the
physiological state by the observation module (next to the GCS derived from it),
so ``avpu_from_state`` and its thresholds must import without the simulator.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import clinosim

_REPO_ROOT = Path(clinosim.__file__).resolve().parent.parent

_PROBE = """
import sys

import numpy as np

sys.path.insert(0, {root!r})

from clinosim.modules.observation import _loc_thresholds
from clinosim.modules.observation.avpu import avpu_from_state
from clinosim.types.clinical import PhysiologicalState

assert _loc_thresholds.LOC_REFRACTORY_SHOCK_THRESHOLD == 0.2
state = PhysiologicalState(perfusion_status=1.0)
assert avpu_from_state(state, "acute_mi", 3, np.random.default_rng(1)) == "A"
leaked = sorted(m for m in sys.modules if m == "clinosim.simulator" or m.startswith("clinosim.simulator."))
assert not leaked, leaked
"""


def test_avpu_imports_from_the_observation_module_without_the_simulator() -> None:
    result = subprocess.run(
        [sys.executable, "-c", _PROBE.format(root=str(_REPO_ROOT))],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_the_simulator_no_longer_holds_the_avpu_inference() -> None:
    from clinosim.simulator import vitals_pipeline

    assert not (_REPO_ROOT / "clinosim" / "simulator" / "_loc_thresholds.py").exists()
    assert not hasattr(vitals_pipeline, "_loc_for")
    assert not hasattr(vitals_pipeline, "_NEURO_DISEASES")
