"""The delivery order sets are reference data (perinatal.yaml), not code (Issue #4199).

The expected tuples are the values the cesarean and vaginal bundles had when they
lived in ``simulate_delivery_encounter``; the loaded YAML must equal them, in the
same order, with the same float values.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from pydantic import ValidationError

from clinosim.locale.loader import load_perinatal_config
from clinosim.locale.loaders.clinical import DeliveryOrderRow, load_delivery_order_sets

# (id_suffix, drug, dose, unit, route, offset)
_CESAREAN = [
    ("CSCF", "Cefazolin", 2.0, "g", "IV", timedelta(minutes=-30)),
    ("CSBP", "Bupivacaine", 12.0, "mg", "IT", timedelta(minutes=0)),
    ("CSFN", "Fentanyl", 25.0, "mcg", "IT", timedelta(minutes=0)),
    ("CSOD", "Ondansetron", 4.0, "mg", "IV", timedelta(minutes=0)),
    ("CSOX", "Oxytocin", 10.0, "U", "IV", timedelta(minutes=10)),
]
_VAGINAL = [
    ("VDIV", "Lactated Ringer", 125.0, "mL/h", "IV", timedelta(hours=-2)),
    ("VDOX", "Oxytocin", 10.0, "U", "IM", timedelta(minutes=0)),
]


def _tuples(rows):
    return [
        (r["id_suffix"], r["drug_name"], r["dose"], r["unit"], r["route"], timedelta(minutes=r["offset_minutes"]))
        for r in rows
    ]


def test_cesarean_intraoperative_orders_equal_previous_tuples():
    rows = load_delivery_order_sets()["cesarean"]
    assert _tuples(rows) == _CESAREAN
    assert [r["intent_key"] for r in rows] == [t[0] for t in _CESAREAN]
    assert all(isinstance(r["dose"], float) for r in rows)


def test_vaginal_intrapartum_orders_equal_previous_tuples():
    rows = load_delivery_order_sets()["vaginal"]
    assert _tuples(rows) == _VAGINAL
    assert [r["intent_key"] for r in rows] == [t[0] for t in _VAGINAL]
    assert all(isinstance(r["dose"], float) for r in rows)


def test_perinatal_config_carries_the_blocks():
    cfg = load_perinatal_config()
    assert cfg["cesarean"]["intraoperative_orders"]
    assert cfg["vaginal"]["intrapartum_orders"]


def test_row_model_forbids_unknown_keys():
    with pytest.raises(ValidationError):
        DeliveryOrderRow(
            id_suffix="X",
            drug="D",
            dose=1.0,
            unit="mg",
            route="IV",
            offset_minutes=0,
            intent_key="X",
            bogus=1,
        )
