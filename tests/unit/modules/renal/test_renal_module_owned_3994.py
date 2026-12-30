"""The renal care code is owned by ``renal`` (Issue #3994).

The antibiotic renal dose bands, the AKI response and renal replacement are read
by the document narrative and the simulator, so they live in the domain module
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

from clinosim.modules.renal import aki_response, renal_antibiotic_dose, renal_replacement

assert aki_response.load_aki_response_rules().creatinine_lab
assert renal_replacement.load_renal_replacement_rules().medical_response_days
assert renal_antibiotic_dose.RenalAntibioticDosing.model_fields
assert not aki_response.aki_course([]).is_active
leaked = sorted(m for m in sys.modules if m == "clinosim.simulator" or m.startswith("clinosim.simulator."))
assert not leaked, leaked
"""


def test_renal_code_imports_from_renal_without_the_simulator() -> None:
    result = subprocess.run(
        [sys.executable, "-c", _PROBE.format(root=str(_REPO_ROOT))],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_the_simulator_no_longer_holds_the_renal_code() -> None:
    simulator = _REPO_ROOT / "clinosim" / "simulator"
    for name in ("renal_antibiotic_dose.py", "aki_response.py", "renal_replacement.py"):
        assert not (simulator / name).exists(), name
    for name in ("renal_antibiotic_dosing.yaml", "aki_response.yaml", "renal_replacement.yaml"):
        assert not (simulator / "reference_data" / name).exists(), name
    # The renal drug list of the admission and discharge holds is drug_safety's (Issue #4207).
    assert not (simulator / "reference_data" / "renal_medication_rules.yaml").exists()
