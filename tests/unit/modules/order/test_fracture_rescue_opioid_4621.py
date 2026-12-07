"""A hip or wrist fracture stay orders a rescue opioid (Issue #4621).

The pain line of both protocols once read "+ PRN opioid", which named no drug and
no dose, so no opioid was ever ordered. Each protocol now has a separate
supportive line with a named drug, dose and route of the label read: US oxycodone
5 mg PO q6h PRN (oxycodone hydrochloride tablets label, 5 to 15 mg every 4 to 6
hours as needed), JP morphine 5 mg SC as needed (morphine hydrochloride injection
添付文書, 1回5〜10mgを皮下に注射, no interval stated).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pytest
import yaml

import clinosim
from clinosim.codes.drugs import drug_classes
from clinosim.modules.order.engine import place_admission_orders
from clinosim.types.encounter import OrderType

pytestmark = pytest.mark.unit

_DISEASES = Path(clinosim.__file__).parent / "modules" / "disease" / "reference_data"
_KEYS = {"JP": "japan", "US": "us"}
_EXPECTED = {
    "US": ("oxycodone", 5.0, "mg", "PO", "Q6H PRN"),
    "JP": ("morphine", 5.0, "mg", "SC", "PRN"),
}


@pytest.mark.parametrize("disease", ["hip_fracture", "wrist_fracture_surgical"])
@pytest.mark.parametrize("country", ["US", "JP"])
def test_the_stay_orders_one_rescue_opioid_with_the_labelled_regimen(disease: str, country: str) -> None:
    protocol = yaml.safe_load((_DISEASES / f"{disease}.yaml").read_text(encoding="utf-8"))
    orders = place_admission_orders(
        protocol, "P1", "E1", datetime(2025, 3, 1, 9), _KEYS[country], np.random.default_rng(0), patient_weight_kg=70.0
    )
    opioids = [o for o in orders if o.order_type == OrderType.MEDICATION and "opioid" in drug_classes(o.drug_id or "")]
    drug_id, dose, unit, route, frequency = _EXPECTED[country]
    assert [(o.drug_id, o.dose_quantity, o.dose_unit, o.route, o.frequency) for o in opioids] == [
        (drug_id, dose, unit, route, frequency)
    ]
