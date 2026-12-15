"""SNOMED severity qualifiers carry the right display (Issue #2259; Issue #4950).

clinosim holds no Japanese SNOMED CT label (Issue #4926): Japanese output writes the severity through its own
code system (``locale/jp/code_mapping_snomed.yaml``), so only the US preferred term is checked here.
"""

from __future__ import annotations

import pytest

from clinosim.codes import lookup

pytestmark = pytest.mark.unit

# The US preferred terms of the Global Patient Set.
_EXPECTED = {"24484000": "Severe", "6736007": "Moderate severity", "255604002": "Mild"}


@pytest.mark.parametrize("code", sorted(_EXPECTED))
def test_severity_code_displays(code: str) -> None:
    assert lookup("snomed-ct", code, "en") == _EXPECTED[code]
