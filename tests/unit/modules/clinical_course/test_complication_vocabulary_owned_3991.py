"""The complication vocabulary is owned by ``clinical_course`` (Issue #3991).

The event schema, the coded diagnosis of a complication and the derived
delirium are read by document, output, observation and the validator, so they
live in the domain module and must import without the simulator. (The lazy
protocol check of ``complication_dx._table()`` goes through
``clinosim.modules.disease.protocol``, whose own import chain reaches the
simulator through the FHIR output package; that is a separate boundary entry
and is not part of this guard.)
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

from clinosim.modules.clinical_course import complication_dx, complications, delirium

assert complications.normalize_complication("delirium")["name"] == "delirium"
assert delirium.delirium_code()
leaked = sorted(m for m in sys.modules if m == "clinosim.simulator" or m.startswith("clinosim.simulator."))
assert not leaked, leaked
"""


def test_vocabulary_imports_from_clinical_course_without_the_simulator() -> None:
    result = subprocess.run(
        [sys.executable, "-c", _PROBE.format(root=str(_REPO_ROOT))],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_the_simulator_no_longer_holds_the_vocabulary() -> None:
    simulator = _REPO_ROOT / "clinosim" / "simulator"
    for name in ("complications.py", "complication_dx.py", "delirium.py"):
        assert not (simulator / name).exists(), name
    for name in ("complication_diagnosis_codes.yaml", "delirium_derivation.yaml"):
        assert not (simulator / "reference_data" / name).exists(), name
