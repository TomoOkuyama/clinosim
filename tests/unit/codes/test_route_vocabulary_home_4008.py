"""#4008: the route vocabulary and its YAML validators live in ``clinosim.codes.route``.

The foundation layer (``locale``) and the domain modules (``disease``,
``encounter``) validate their YAML against the route vocabulary at load time;
it is a coded vocabulary, so it belongs to ``codes`` and must be importable
without any module, simulator or output code.
"""

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_PUBLIC = (
    "ROUTE_SNOMED",
    "ROUTE_ALIASES",
    "ROUTE_TEXT_ONLY_BY_DESIGN",
    "KNOWN_ROUTE_VOCABULARY",
    "iter_route_values",
    "validate_yaml_route_value",
)


def test_route_vocabulary_imports_alone_in_a_fresh_interpreter():
    code = textwrap.dedent(
        f"""
        import sys
        from clinosim.codes.route import {", ".join(_PUBLIC)}
        assert ROUTE_SNOMED and ROUTE_ALIASES and ROUTE_TEXT_ONLY_BY_DESIGN and KNOWN_ROUTE_VOCABULARY
        leaked = sorted(m for m in sys.modules if m.startswith(("clinosim.simulator", "clinosim.modules")))
        assert not leaked, leaked
        """
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=Path.cwd(), env=_env())
    assert result.returncode == 0, result.stderr


def _env():
    import os

    return {**os.environ, "PYTHONPATH": str(Path.cwd())}


def test_output_reference_data_keeps_no_route_definitions():
    from clinosim.modules.output.fhir_r4.lib import reference_data

    left = [n for n in dir(reference_data) if "ROUTE" in n.upper()]
    assert left == [], left


def test_unknown_route_error_names_the_codes_file():
    from clinosim.codes.route import validate_yaml_route_value

    with pytest.raises(ValueError, match=r"clinosim/codes/route\.py"):
        validate_yaml_route_value("PPO_TYPO", source="test")
