"""The true-lab derivation is owned by ``observation`` (Issue #4143).

Every encounter kind (inpatient daily loop, ED, outpatient, unknown condition)
and the medication-monitoring enricher take a patient's true lab values from
``patient_true_labs`` and report an eGFR on the creatinine measured with it via
``relate_egfr_to_creatinine``. Both are domain logic, not orchestration, so they
live in ``clinosim.modules.observation.true_labs`` and import without the
simulator, in a fresh interpreter, whichever of ``observation`` and
``physiology`` is imported first.
"""

from __future__ import annotations

import ast
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

import clinosim
from clinosim import fired_counters

pytestmark = pytest.mark.unit

_REPO_ROOT = Path(clinosim.__file__).resolve().parent.parent

_PROBE = """
import sys
from datetime import datetime
from types import SimpleNamespace

sys.path.insert(0, {root!r})

{first}
from clinosim.modules.observation.true_labs import patient_true_labs, relate_egfr_to_creatinine
from clinosim.types.clinical import PhysiologicalState

patient = SimpleNamespace(
    patient_id="P1", sex="F", age=64, chronic_conditions=[], current_medications=[], longitudinal_history=[]
)
labs = patient_true_labs(PhysiologicalState(), patient, datetime(2025, 6, 1, 9), {{}})
assert "Creatinine" in labs and "eGFR" in labs, sorted(labs)
assert relate_egfr_to_creatinine([], patient, "US") == []
leaked = sorted(m for m in sys.modules if m == "clinosim.simulator" or m.startswith("clinosim.simulator."))
assert not leaked, leaked
"""


@pytest.mark.parametrize(
    "first",
    ["", "import clinosim.modules.physiology.engine", "import clinosim.modules.observation.engine"],
    ids=["true_labs_first", "physiology_first", "observation_engine_first"],
)
def test_true_labs_import_from_observation_without_the_simulator(first: str) -> None:
    result = subprocess.run(
        [sys.executable, "-c", _PROBE.format(root=str(_REPO_ROOT), first=first)],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_the_simulator_no_longer_holds_the_true_lab_derivation() -> None:
    """No definition and no alias is left in ``lab_pipeline``: the result
    pipeline imports ``relate_egfr_to_creatinine`` from observation."""
    from clinosim.modules.observation import true_labs
    from clinosim.simulator import lab_pipeline

    source = Path(lab_pipeline.__file__).read_text(encoding="utf-8")
    for name in ("patient_true_labs", "relate_egfr_to_creatinine", "_patient_egfr", "_patient_country"):
        assert f"def {name}(" not in source, name
    assert "patient_true_labs" not in vars(lab_pipeline)
    assert lab_pipeline.relate_egfr_to_creatinine is true_labs.relate_egfr_to_creatinine


def test_monitoring_imports_nothing_from_the_simulator() -> None:
    path = _REPO_ROOT / "clinosim" / "modules" / "monitoring" / "enricher.py"
    imported = [
        node.module
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.ImportFrom) and node.module
    ]
    assert not [m for m in imported if m == "clinosim.simulator" or m.startswith("clinosim.simulator.")]


def test_the_moved_functions_count_that_they_ran() -> None:
    """RNG-neutral fired counters (``clinosim.fired_counters``) at each moved path."""
    from clinosim.modules.observation.true_labs import patient_true_labs, relate_egfr_to_creatinine
    from clinosim.types.clinical import PhysiologicalState
    from clinosim.types.encounter import Order, OrderResult, OrderStatus, OrderType

    patient = SimpleNamespace(
        patient_id="P1", sex="M", age=70, chronic_conditions=[], current_medications=[], longitudinal_history=[]
    )
    at = datetime(2026, 1, 5, 6)

    def _order(name: str, value: float) -> Order:
        return Order(
            order_id=f"O-{name}",
            patient_id="P1",
            order_type=OrderType.LAB,
            display_name=name,
            status=OrderStatus.RESULTED,
            result=OrderResult(lab_name=name, value=value, unit="", result_datetime=at),
        )

    fired_counters.reset()
    try:
        patient_true_labs(PhysiologicalState(), patient, at, {})
        relate_egfr_to_creatinine([_order("Creatinine", 1.2), _order("eGFR", 60.0)], patient, "US")
        child = SimpleNamespace(**{**vars(patient), "age": 0})
        relate_egfr_to_creatinine([_order("eGFR", 60.0)], child, "US")
        counts = fired_counters.snapshot()
    finally:
        fired_counters.reset()
    assert counts == {
        "observation.true_labs.derived": 1,
        "observation.egfr.related": 1,
        "observation.egfr.cancelled": 1,
    }
