"""CIF contract constants live in ``clinosim.types.encounter`` (Issue #3998, design 3.1).

``ED_DEPARTMENT_ID`` / ``ED_WARD_ID`` (values of ``Encounter.department_id`` and
``ward_id`` of an ED encounter) and ``ACUTE_COURSE_MAX_DAYS`` (the longest
discharge-prescription course treated as finite) are read by the FHIR output,
which must not import the simulator. The event reference vocabulary lives in the
validator, its only consumer. A fresh interpreter is used because the test
process may already have imported ``clinosim.simulator``.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]


def _run(code: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=_ROOT,
        env={**os.environ, "PYTHONPATH": str(_ROOT)},
        capture_output=True,
        text=True,
    )


_NO_SIMULATOR = (
    "loaded = sorted(m for m in sys.modules if m == 'clinosim.simulator' or m.startswith('clinosim.simulator.'))\n"
    "assert not loaded, loaded\n"
)


def test_constants_import_from_types_without_loading_the_simulator() -> None:
    result = _run(
        "import sys\n"
        "from clinosim.types.encounter import ACUTE_COURSE_MAX_DAYS, ED_DEPARTMENT_ID, ED_WARD_ID\n"
        "assert (ED_DEPARTMENT_ID, ED_WARD_ID, ACUTE_COURSE_MAX_DAYS) == ('emergency_medicine', 'ER', 14)\n"
        + _NO_SIMULATOR
    )
    assert result.returncode == 0, result.stderr


def test_event_refs_import_from_the_validator_without_loading_the_simulator() -> None:
    result = _run(
        "import sys\n"
        "from clinosim.modules.validator.event_refs import event_ref_kind\n"
        "assert event_ref_kind('annual_health_screening') == 'encounter'\n" + _NO_SIMULATOR
    )
    assert result.returncode == 0, result.stderr


def test_the_vocabulary_still_reads_the_pediatric_schedule() -> None:
    """The schedule path is built from the module's own location; a move that
    forgot to adjust it would silently yield an empty set of labels."""
    from clinosim.modules.validator.event_refs import _pediatric_labels, event_ref_kind

    assert "well_child_infant" in _pediatric_labels()
    assert event_ref_kind("well_child_infant") == "label"


def test_old_homes_define_none_of_them() -> None:
    from clinosim.simulator import _ed_thresholds, _stay_thresholds

    assert not hasattr(_ed_thresholds, "ED_DEPARTMENT_ID") and not hasattr(_ed_thresholds, "ED_WARD_ID")
    assert not hasattr(_stay_thresholds, "ACUTE_COURSE_MAX_DAYS")
    assert not (_ROOT / "clinosim" / "simulator" / "event_refs.py").exists()
