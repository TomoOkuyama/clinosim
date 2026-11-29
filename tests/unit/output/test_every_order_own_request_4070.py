"""Issue #4070: an administered medication order is its own MedicationRequest.

The exact-duplicate guard of the request builder (Issue #1177) folded a later
order of the same drug, dose and route authored on the same calendar day into
the earlier request, and the administrations of the folded order then
referenced the earlier request, whose period had already ended. An order with
administrations is never folded: each MedicationAdministration references the
request of its own order. An order that nothing was administered from, and
that repeats an earlier request exactly, is still folded (the documented
intent of the guard).
"""

from __future__ import annotations

from typing import Any

import pytest

from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.inline_bb import (
    _bb_medication_admins,
    _bb_medication_requests,
    _dedup_medication_requests,
)
from clinosim.modules.output.fhir_r4.medications.medications import _resolve_mr_id

pytestmark = pytest.mark.unit

ENC = "ENC-POP-000001-abc"


def _order(order_id: str, ordered: str, end: str, drug: str = "Patiromer") -> dict[str, Any]:
    return {
        "order_id": order_id,
        "order_type": "medication",
        "display_name": drug,
        "ordered_by": "DR-001",
        "encounter_id": ENC,
        "ordered_datetime": ordered,
        "end_datetime": end,
        "dose": "8.4 g",
        "route": "PO",
        "frequency": "once",
    }


def _mar(order_id: str, at: str, drug: str = "Patiromer") -> dict[str, Any]:
    return {
        "order_id": order_id,
        "drug_name": drug,
        "scheduled_datetime": at,
        "actual_datetime": at,
        "status": "given",
        "dose": "8.4 g",
        "route": "PO",
    }


def _ctx(orders: list[dict[str, Any]], mars: list[dict[str, Any]]) -> BundleContext:
    record = {
        "patient": {"patient_id": "POP-000001", "sex": "F"},
        "encounters": [
            {
                "encounter_id": ENC,
                "encounter_type": "inpatient",
                "status": "finished",
                "admission_datetime": "2024-06-15T08:00:00",
                "discharge_datetime": "2024-06-25T12:00:00",
            }
        ],
        "clinical_diagnosis": {"admission_diagnosis_code": "N17.9", "discharge_diagnosis_code": "N17.9"},
        "orders": orders,
        "medication_administrations": mars,
    }
    return BundleContext(
        record=record,
        country="US",
        roster_map={},
        hospital_config={},
        patient_data=record["patient"],
        patient_id="POP-000001",
        is_readmission=False,
        prior_encounter_id=None,
        primary_dx_code="N17.9",
        admit_dx_code="N17.9",
        admit_dx_system="icd-10-cm",
        primary_enc_id=ENC,
        patient_sex="F",
    )


def _requests_and_administrations(ctx: BundleContext) -> tuple[list[dict], list[dict]]:
    requests = _bb_medication_requests(ctx)
    ctx.emitted_mr_ids = {str(r["id"]) for r in requests}
    return requests, _bb_medication_admins(ctx)


def test_two_administered_orders_of_one_drug_on_one_day_are_two_requests() -> None:
    first = _order("ORD-D2", "2024-06-17T07:50:00", "2024-06-17T08:34:00")
    later = _order("ORD-D3", "2024-06-17T22:12:00", "2024-06-17T23:10:00")
    mars = [_mar("ORD-D2", "2024-06-17T08:34:00"), _mar("ORD-D3", "2024-06-17T23:10:00")]
    requests, administrations = _requests_and_administrations(_ctx([first, later], mars))
    assert {r["id"] for r in requests} == {_resolve_mr_id("ORD-D2"), _resolve_mr_id("ORD-D3")}
    by_time = {a["effectiveDateTime"][:16]: a["request"]["reference"] for a in administrations}
    assert by_time == {
        "2024-06-17T08:34": f"MedicationRequest/{_resolve_mr_id('ORD-D2')}",
        "2024-06-17T23:10": f"MedicationRequest/{_resolve_mr_id('ORD-D3')}",
    }


def test_every_administration_references_the_request_of_its_own_order() -> None:
    orders = [
        _order(f"ORD-D{d}", f"2024-06-{15 + d:02d}T08:00:00", f"2024-06-{15 + d:02d}T09:00:00") for d in range(3)
    ] + [_order("ORD-D3b", "2024-06-17T20:00:00", "2024-06-17T21:00:00")]
    mars = [_mar(o["order_id"], o["end_datetime"]) for o in orders]
    requests, administrations = _requests_and_administrations(_ctx(orders, mars))
    assert len(requests) == len(orders)
    assert sorted(a["request"]["reference"] for a in administrations) == sorted(
        f"MedicationRequest/{_resolve_mr_id(o['order_id'])}" for o in orders
    )
    ends = {r["id"]: r["dispenseRequest"]["validityPeriod"]["end"][:16] for r in requests}
    for a in administrations:
        assert a["effectiveDateTime"][:16] <= ends[a["request"]["reference"].split("/")[1]]


def test_an_unadministered_exact_repeat_is_still_folded() -> None:
    first = _order("ORD-A", "2024-06-17T07:50:00", "2024-06-17T08:34:00")
    repeat = _order("ORD-B", "2024-06-17T22:12:00", "2024-06-17T23:10:00")
    requests, _ = _requests_and_administrations(_ctx([first, repeat], [_mar("ORD-A", "2024-06-17T08:34:00")]))
    assert [r["id"] for r in requests] == [_resolve_mr_id("ORD-A")]


def test_the_exact_duplicate_guard_keeps_a_protected_request() -> None:
    def mr(mid: str) -> dict[str, Any]:
        return {
            "id": mid,
            "authoredOn": "2024-06-17T07:50:00Z",
            "medicationCodeableConcept": {"text": "Patiromer"},
            "dosageInstruction": [{"text": "8.4 g", "route": {"coding": [{"code": "26643006"}]}}],
        }

    aliases: dict[str, str] = {}
    kept = _dedup_medication_requests([mr("mr-a"), mr("mr-b")], aliases=aliases, protected={"mr-b"})
    assert [m["id"] for m in kept] == ["mr-a", "mr-b"] and aliases == {}
