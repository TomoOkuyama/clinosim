"""The triple antithrombotic limit is owned by ``drug_safety`` (Issue #4004).

``limit_triple_antithrombotic`` reads the ``triple_therapy_after_acs`` plan of
the drug-safety rules and is called by the patient module, so it lives in
``drug_safety`` and must import without the simulator.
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

sys.path.insert(0, {root!r})

from clinosim.modules import drug_safety

items = [
    {{"drug_name": "Aspirin", "dose": "", "duration_days": 28}},
    {{"drug_name": "Ticagrelor", "dose": "", "duration_days": 28}},
]
drug_safety.limit_triple_antithrombotic(items, home_medications=["Apixaban"])
assert [i["drug_name"] for i in items] == ["Aspirin", "Clopidogrel"], items
assert items[0]["duration_days"] == 7
leaked = sorted(m for m in sys.modules if m == "clinosim.simulator" or m.startswith("clinosim.simulator."))
assert not leaked, leaked
"""


def test_limit_triple_antithrombotic_imports_from_drug_safety_without_the_simulator() -> None:
    result = subprocess.run(
        [sys.executable, "-c", _PROBE.format(root=str(_REPO_ROOT))],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_the_simulator_no_longer_defines_the_limit() -> None:
    source = (_REPO_ROOT / "clinosim" / "simulator" / "discharge_rx.py").read_text(encoding="utf-8")
    assert "def limit_triple_antithrombotic" not in source
    assert "from clinosim.modules.drug_safety import limit_triple_antithrombotic" in source
