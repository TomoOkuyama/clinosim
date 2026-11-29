"""Issue #4009: the JP country plug-ins use public names only.

The copay helpers (age, age gates, the category rate) are public functions of
``clinosim.modules.identity.copay`` and the JP copay rule and lab coding import
nothing private from another package.
"""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_JP = Path(__file__).resolve().parents[4] / "clinosim" / "countries" / "jp"


def _fresh(code: str) -> str:
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    return out.stdout.strip()


def test_copay_helpers_import_alone_without_simulator_or_fhir_builder() -> None:
    code = (
        "import sys\n"
        "from clinosim.modules.identity.copay import age_gate_config, age_on, category_copay_pct\n"
        "bad = [m for m in sys.modules if m == 'clinosim.simulator' or m.startswith('clinosim.simulator.')"
        " or m.startswith('clinosim.modules.output')]\n"
        "print(','.join(bad) or 'clean')\n"
    )
    assert _fresh(code) == "clean"


def test_category_rate_registered_from_identity_copay() -> None:
    from clinosim.country_profile import implementation
    from clinosim.modules.identity.copay import category_copay_pct

    assert implementation("copay_rule", "US") is category_copay_pct


def test_analyte_to_slice_name_is_public() -> None:
    from clinosim.modules.output.fhir_r4.labs import coding_strategy

    assert len(coding_strategy.ANALYTE_TO_SLICE_NAME) == 20
    assert not hasattr(coding_strategy, "_ANALYTE_TO_SLICE_NAME")


@pytest.mark.parametrize("name", ["copay.py", "lab_coding.py"])
def test_jp_plugin_imports_no_private_name_of_another_package(name: str) -> None:
    tree = ast.parse((_JP / name).read_text(encoding="utf-8"))
    private = [
        f"{node.module}.{alias.name}"
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("clinosim")
        for alias in node.names
        if alias.name.startswith("_")
    ]
    assert private == []
