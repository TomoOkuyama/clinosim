"""Issue #4083: no CIF medication order is folded into another request at export.

The MedicationRequest builder dropped, at export, a request that repeated an
earlier one exactly (drug text, authoring day, dose text, route; Issue #1177)
or repeated the therapeutic class of one authored the same day (Issues #1176 /
#1179), when nothing had been administered from it. The CIF order then had no
MedicationRequest. The CIF is the record: an order that changes nothing is not
written to CIF (the escalation check of Issue #4083), and every order the CIF
holds is exported as its own request, with the status its order has (an order
cancelled or stopped before a dose was given says so). The take-home
prescription is exported the same way, item by item.
"""

from __future__ import annotations

from typing import Any

import pytest

from clinosim.modules.output.fhir_r4.lib.inline_bb import (
    _bb_discharge_medication_requests,
    _bb_medication_requests,
)
from clinosim.modules.output.fhir_r4.medications.medications import _resolve_mr_id
from tests.unit.output.test_every_order_own_request_4070 import _ctx, _mar, _order

pytestmark = pytest.mark.unit


def _status_by_order(requests: list[dict], orders: list[dict]) -> dict[str, str]:
    by_id = {r["id"]: r["status"] for r in requests}
    return {o["order_id"]: by_id.get(_resolve_mr_id(o["order_id"]), "") for o in orders}


def test_a_cancelled_exact_repeat_is_its_own_request_with_its_status() -> None:
    # An escalation order written beside the day's identical archetype order,
    # cancelled by the supersede pass before a dose was given.
    given = _order("ORD-START-D3", "2024-06-18T22:01:00", "2024-06-19T09:00:00", drug="Meropenem 1g IV q12h")
    repeat = {
        **_order("ORD-ESC-D3", "2024-06-18T22:01:00", "", drug="Meropenem 1g IV q12h"),
        "status": "cancelled",
    }
    repeat.pop("end_datetime")
    mars = [_mar("ORD-START-D3", "2024-06-18T22:30:00", drug="Meropenem 1g IV q12h")]
    requests = _bb_medication_requests(_ctx([given, repeat], mars))
    assert _status_by_order(requests, [given, repeat])["ORD-ESC-D3"] == "cancelled"
    assert len(requests) == 2


def test_a_cancelled_oral_step_down_beside_its_iv_course_is_its_own_request() -> None:
    iv = {**_order("ORD-COMPTX-0", "2024-06-17T13:00:00", "2024-06-17T13:58:00", drug="Pantoprazole"), "route": "IV"}
    oral = {
        **_order("ORD-COMPTX-1", "2024-06-17T13:00:00", "", drug="Pantoprazole"),
        "route": "PO",
        "frequency": "DAILY",
        "status": "cancelled",
        "administration_start": "2024-06-20T13:00:00",
    }
    oral.pop("end_datetime")
    requests = _bb_medication_requests(_ctx([iv, oral], [_mar("ORD-COMPTX-0", "2024-06-17T13:58:00")]))
    assert _status_by_order(requests, [iv, oral]) == {"ORD-COMPTX-0": "completed", "ORD-COMPTX-1": "cancelled"}


def test_two_unadministered_orders_of_one_class_on_one_day_are_two_requests() -> None:
    orders = [
        _order("ORD-A", "2024-06-17T08:00:00", "2024-06-17T09:00:00", drug="Enalapril 5mg PO daily"),
        _order("ORD-B", "2024-06-17T10:00:00", "2024-06-17T11:00:00", drug="Candesartan 8mg PO daily"),
    ]
    requests = _bb_medication_requests(_ctx(orders, []))
    assert {r["id"] for r in requests} == {_resolve_mr_id("ORD-A"), _resolve_mr_id("ORD-B")}


def test_every_cif_medication_order_has_its_request() -> None:
    orders = [
        _order(f"ORD-{i}", "2024-06-17T08:00:00", "2024-06-17T09:00:00", drug=drug)
        for i, drug in enumerate(["Omeprazole 20mg", "Omeprazole 20mg", "Lansoprazole 30mg", "Warfarin 3mg"])
    ]
    requests = _bb_medication_requests(_ctx(orders, []))
    assert sorted(r["id"] for r in requests) == sorted(_resolve_mr_id(o["order_id"]) for o in orders)


def test_every_take_home_prescription_item_is_its_own_request() -> None:
    ctx = _ctx([], [])
    items: list[dict[str, Any]] = [
        {"drug_name": "Omeprazole", "dose": "20mg", "route": "PO", "frequency": "daily", "duration_days": 14},
        {"drug_name": "Lansoprazole", "dose": "30mg", "route": "PO", "frequency": "daily", "duration_days": 14},
        {"drug_name": "Omeprazole", "dose": "20mg", "route": "PO", "frequency": "daily", "duration_days": 14},
    ]
    ctx.record["discharge_prescription"] = {
        "issue_datetime": "2024-06-25T10:00:00",
        "prescriber_id": "DR-001",
        "items": items,
    }
    assert len(_bb_discharge_medication_requests(ctx)) == len(items)
