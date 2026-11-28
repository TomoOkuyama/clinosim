"""``clinosim.log`` is a foundation module (Issue #3993, design 3.1: layer L0).

The structured simulation log is written by the output adapters, the narrative
passes and the population module, so it must be importable without loading the
simulator. A fresh interpreter is used because the test process may already
have imported ``clinosim.simulator``.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]


def test_log_imports_without_loading_the_simulator() -> None:
    code = (
        "import sys\n"
        "from clinosim import log\n"
        "assert callable(log.configure) and callable(log.info) and callable(log.phase)\n"
        "loaded = sorted(m for m in sys.modules if m == 'clinosim.simulator' or m.startswith('clinosim.simulator.'))\n"
        "assert not loaded, loaded\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=_ROOT,
        env={**os.environ, "PYTHONPATH": str(_ROOT)},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_log_keeps_its_logger_name_and_leaves_no_file_at_the_old_path() -> None:
    from clinosim import log

    assert log._LOGGER_NAME == "clinosim.sim"
    assert not (_ROOT / "clinosim" / "simulator" / "log.py").exists()
