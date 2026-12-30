"""The device removal rule is owned by ``device`` (Issue #4000).

The placement and removal dates of a device, the extubation date and the
non-invasive ventilation dates are called by the device engine, so they live in
the device module and must import without the simulator.
"""

from __future__ import annotations

import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

import clinosim

_REPO_ROOT = Path(clinosim.__file__).resolve().parent.parent

_PROBE = """
import sys
from datetime import date, datetime

sys.path.insert(0, {root!r})

from clinosim.modules.device import device_removal

assert device_removal.load_device_removal_rules().kinds
assert device_removal.to_date(datetime(2026, 1, 2, 3)) == date(2026, 1, 2)
assert device_removal.to_date("2026-01-02") == date(2026, 1, 2)
assert device_removal.to_date(None) is None
leaked = sorted(m for m in sys.modules if m == "clinosim.simulator" or m.startswith("clinosim.simulator."))
assert not leaked, leaked
"""


def test_device_removal_imports_from_the_device_module_without_the_simulator() -> None:
    result = subprocess.run(
        [sys.executable, "-c", _PROBE.format(root=str(_REPO_ROOT))],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_the_simulator_no_longer_holds_the_device_removal_rule() -> None:
    simulator = _REPO_ROOT / "clinosim" / "simulator"
    assert not (simulator / "device_removal.py").exists()
    assert not (simulator / "reference_data" / "device_removal.yaml").exists()


def test_to_date_is_public_and_reads_datetimes_dates_and_text() -> None:
    from clinosim.modules.device.device_removal import to_date

    assert to_date(datetime(2026, 3, 4, 5, 6)) == date(2026, 3, 4)
    assert to_date(date(2026, 3, 4)) == date(2026, 3, 4)
    assert to_date("2026-03-04T05:06:00") == date(2026, 3, 4)
    assert to_date("not a date") is None
