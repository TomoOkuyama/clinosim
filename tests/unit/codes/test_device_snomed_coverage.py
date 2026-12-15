"""Smoke test: the three device SNOMED codes resolve via codes.lookup (PR-A)."""

from __future__ import annotations

import pytest

from clinosim.codes import lookup

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "code,expected_en",
    [
        ("52124006", "Central venous catheter"),
        ("23973005", "Indwelling urinary catheter"),
        ("706172005", "Ventilator"),
    ],
)
def test_device_snomed_codes_resolve_en(code, expected_en):
    display = lookup("snomed-ct", code, "en")
    assert display == expected_en
