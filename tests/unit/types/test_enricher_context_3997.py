"""``EnricherContext`` lives in ``clinosim.types.enricher`` (Issue #3997, design 3.1).

The two modules that only need the type (``diagnosis``, ``order``) must not load
the simulator to get it. A fresh interpreter is used because the test process
may already have imported ``clinosim.simulator``.
"""

from __future__ import annotations

import dataclasses
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]


def test_enricher_context_imports_without_loading_the_simulator() -> None:
    code = (
        "import sys\n"
        "from clinosim.types.enricher import EnricherContext\n"
        "ctx = EnricherContext(config=None, master_seed=1)\n"
        "assert ctx.records == [] and ctx.population is None and ctx.roster is None\n"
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


def test_enricher_context_has_one_definition_with_the_documented_fields() -> None:
    from clinosim.simulator import enrichers
    from clinosim.types.enricher import EnricherContext

    assert not hasattr(enrichers, "EnricherContext") or enrichers.EnricherContext is EnricherContext
    assert EnricherContext.__module__ == "clinosim.types.enricher"
    fields = dataclasses.fields(EnricherContext)
    assert [f.name for f in fields] == ["config", "master_seed", "population", "records", "roster"]
    required = [f.name for f in fields if f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING]
    assert required == ["config", "master_seed"]
    assert fields[3].default_factory is list
