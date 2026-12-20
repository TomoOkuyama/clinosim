"""A Japanese discharge prescription carries no stay regimen in the FHIR reader (Issue #5065).

The reader keeps a discharge prescription apart from the stay's orders; the Japanese export marks it with the
medication category code ``DCG`` (退院処方) rather than ``discharge``, so a home medication that was never
given (it ends at the discharge) was read as running when the prescription that continues it starts.
"""

from __future__ import annotations

import pytest

from tests.invariants.fhir import _regimen

pytestmark = pytest.mark.unit


def _request(category_code: str) -> dict:
    return {
        "category": [{"coding": [{"code": category_code}]}],
        "dosageInstruction": [
            {"doseAndRate": [{"doseQuantity": {"value": 100, "unit": "mcg"}}], "timing": {"repeat": {"frequency": 1}}}
        ],
    }


@pytest.mark.parametrize("code", ["discharge", "DCG"])
def test_a_discharge_prescription_has_no_regimen(code: str) -> None:
    assert _regimen(_request(code)) is None


def test_a_community_prescription_keeps_its_regimen() -> None:
    assert _regimen(_request("OHP")) is not None
