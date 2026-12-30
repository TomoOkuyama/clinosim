"""Statin monitoring and ketoacidosis resolution are owned by ``metabolic`` (Issue #4001).

The outpatient note reads the statin rules and the simulator applies both rule
sets, so they live in the domain module and must import without the simulator.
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

from clinosim.modules.metabolic import ketoacidosis_resolution, statin_monitoring

assert statin_monitoring.load_statin_monitoring_rules().countries
assert ketoacidosis_resolution.load_ketoacidosis_resolution_rules().disease_ids
assert not ketoacidosis_resolution.is_ketoacidosis_resolved([], __import__("datetime").datetime(2025, 1, 1))
leaked = sorted(m for m in sys.modules if m == "clinosim.simulator" or m.startswith("clinosim.simulator."))
assert not leaked, leaked
"""


def test_metabolic_code_imports_from_metabolic_without_the_simulator() -> None:
    result = subprocess.run(
        [sys.executable, "-c", _PROBE.format(root=str(_REPO_ROOT))],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_the_simulator_no_longer_holds_the_metabolic_code() -> None:
    simulator = _REPO_ROOT / "clinosim" / "simulator"
    for name in ("statin_monitoring.py", "ketoacidosis_resolution.py"):
        assert not (simulator / name).exists(), name
    for name in ("statin_monitoring.yaml", "ketoacidosis_resolution.yaml"):
        assert not (simulator / "reference_data" / name).exists(), name
        assert (_REPO_ROOT / "clinosim" / "modules" / "metabolic" / "reference_data" / name).exists(), name
