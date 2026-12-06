"""Issue #2608: every administration has its order.

The tests of the export-time request folding that this file held went with
the folding itself (Issue #4083: no CIF order is folded into another request;
``tests/unit/output/test_every_cif_order_own_request_4083.py``)."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import pytest

from clinosim.modules.newborn.enricher import _add_orders_for_administrations
from clinosim.types.encounter import MedicationAdministration

pytestmark = pytest.mark.unit


def test_newborn_prophylaxis_has_its_order() -> None:
    enc = SimpleNamespace(
        encounter_id="ENC-B", admission_datetime=datetime(2025, 5, 1, 10), attending_physician_id="DR-OB-001"
    )
    rec = SimpleNamespace(patient=SimpleNamespace(patient_id="P1-BABY"), encounters=[enc], orders=[])
    mar = MedicationAdministration(
        order_id="ORD-ENC-B-VITK",
        drug_name="Vitamin K1 (phytonadione) 1 mg IM",
        scheduled_datetime=datetime(2025, 5, 1, 16),
        actual_datetime=datetime(2025, 5, 1, 16),
        route="IM",
    )
    _add_orders_for_administrations(rec, [mar, mar])
    assert [o.order_id for o in rec.orders] == ["ORD-ENC-B-VITK"]
    assert rec.orders[0].route == "IM" and rec.orders[0].ordered_datetime <= mar.actual_datetime
