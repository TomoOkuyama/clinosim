"""The population module owns the pregnancy outcome and publishes the names other packages import (Issue #4005).

A domain module does not import ``clinosim.simulator``, and no package imports a
``_``-prefixed module or name of another package. The checks run in a fresh
interpreter so that an import another test already made cannot hide a dependency.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

pytestmark = pytest.mark.unit

_PUBLIC_NAMES = {
    "clinosim.modules.population.person_identity": (
        "load_name_data",
        "sample_given_name",
        "generate_phone",
        "DEVELOPMENTAL_STAGES",
    ),
    "clinosim.modules.population.pediatric_anthropometry": (
        "load_anthropometric_reference",
        "pediatric_bmi_params",
        "pediatric_height_params",
        "pediatric_snapshot_profile",
    ),
    "clinosim.modules.population.encounter_anthropometry": ("parse_encounter_datetime",),
    "clinosim.modules.population._pregnancy": ("resolve_pregnancy_outcome",),
}


def _fresh(code: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)


def test_pregnancy_outcome_is_importable_without_the_simulator():
    result = _fresh(
        "import sys\n"
        "from clinosim.modules.population._pregnancy import resolve_pregnancy_outcome\n"
        "assert not any(m == 'clinosim.simulator' or m.startswith('clinosim.simulator.') for m in sys.modules), "
        "sorted(m for m in sys.modules if m.startswith('clinosim.simulator'))\n"
        "import numpy as np\n"
        "assert resolve_pregnancy_outcome(30, np.random.default_rng(1))[0] in ('delivery', 'abortion')\n"
    )
    assert result.returncode == 0, result.stderr


def test_the_simulator_no_longer_defines_the_pregnancy_outcome():
    result = _fresh("import clinosim.simulator.perinatal as p\nassert not hasattr(p, 'resolve_pregnancy_outcome')\n")
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("module", sorted(_PUBLIC_NAMES))
def test_public_names_are_importable_from_their_public_module(module):
    names = ", ".join(_PUBLIC_NAMES[module])
    result = _fresh(f"from {module} import {names}\n")
    assert result.returncode == 0, result.stderr
