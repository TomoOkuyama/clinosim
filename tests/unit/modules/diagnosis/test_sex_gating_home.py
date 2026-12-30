"""The ICD-10 sex gating is owned by the diagnosis module (Issue #3996).

``is_sex_locked_for``, ``select_sex_compatible_dx_code`` and the table
``icd10_sex_restrictions.yaml`` live in ``clinosim.modules.diagnosis``; a
domain module must not import ``clinosim.simulator`` (design 3.1).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[4]

_PROBE = """
import sys
from clinosim.modules.diagnosis.sex_gating import (
    SexRestrictionRules,
    is_sex_locked_for,
    select_sex_compatible_dx_code,
)
assert is_sex_locked_for("N41.0", "F") and not is_sex_locked_for("N41.0", "M")
assert not any(m == "clinosim.simulator" or m.startswith("clinosim.simulator.") for m in sys.modules), sorted(
    m for m in sys.modules if m.startswith("clinosim.simulator")
)
"""


def test_sex_gating_imports_from_diagnosis_alone() -> None:
    """A fresh interpreter importing the moved code does not load the simulator."""
    result = subprocess.run(
        [sys.executable, "-c", _PROBE],
        capture_output=True,
        text=True,
        cwd=_ROOT,
        env={"PYTHONPATH": str(_ROOT), "PATH": "", "OMP_NUM_THREADS": "1"},
    )
    assert result.returncode == 0, result.stderr


def test_sex_restriction_table_lives_in_the_diagnosis_module() -> None:
    """The table sits beside the code that loads it, and not in the simulator."""
    assert (_ROOT / "clinosim/modules/diagnosis/reference_data/icd10_sex_restrictions.yaml").is_file()
    assert not (_ROOT / "clinosim/simulator/reference_data/icd10_sex_restrictions.yaml").exists()
    assert not (_ROOT / "clinosim/simulator/sex_gating.py").exists()
