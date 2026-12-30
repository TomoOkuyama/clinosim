"""The route heuristic, the child dosing helpers, the maintenance IV-fluid stop and the
permissive-hypertension window are owned by ``order`` (Issue #3999).

The order engine, the antibiotic enricher and the JP drug-order-code plug-in call
them, so they live in the order module and import without the simulator.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

import clinosim

pytestmark = pytest.mark.unit

_REPO_ROOT = Path(clinosim.__file__).resolve().parent.parent

_PROBE = """
import sys
from datetime import date, datetime

sys.path.insert(0, {root!r})

from clinosim.modules.order import maintenance_iv_fluid, permissive_hypertension, route
from clinosim.modules.order.pediatric_dose import ChildDosing, child_dosing, dose_orders_for_child

assert route.determine_route("Ceftriaxone 1g", "IV infusion") == "IV"
assert route.determine_route("Atorvastatin 20mg", "") == "PO"
assert maintenance_iv_fluid.load_maintenance_iv_fluid_rules().grace_days >= 0
assert maintenance_iv_fluid.load_maintenance_iv_fluid_rules().maintenance_regimen == "maintenance"
assert permissive_hypertension.load_permissive_hypertension_rules().held_classes
assert permissive_hypertension.permissive_windows([]) == ()
assert issubclass(ChildDosing, tuple)
assert dose_orders_for_child([], None) is None
leaked = sorted(m for m in sys.modules if m == "clinosim.simulator" or m.startswith("clinosim.simulator."))
assert not leaked, leaked
"""


def test_the_helpers_import_from_the_order_module_without_the_simulator() -> None:
    result = subprocess.run(
        [sys.executable, "-c", _PROBE.format(root=str(_REPO_ROOT))],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_the_simulator_no_longer_holds_the_moved_code() -> None:
    simulator = _REPO_ROOT / "clinosim" / "simulator"
    for name in ("maintenance_iv_fluid.py", "permissive_hypertension.py"):
        assert not (simulator / name).exists(), name
    for name in ("maintenance_iv_fluid.yaml", "permissive_hypertension_hold.yaml"):
        assert not (simulator / "reference_data" / name).exists(), name
    helpers = (simulator / "helpers.py").read_text(encoding="utf-8")
    pipeline = (simulator / "medication_pipeline.py").read_text(encoding="utf-8")
    assert "def _determine_route" not in helpers
    assert "class ChildDosing" not in pipeline
    assert "def child_dosing" not in pipeline
    assert "def dose_orders_for_child" not in pipeline
