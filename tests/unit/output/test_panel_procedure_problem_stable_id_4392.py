"""Panel, CIF-procedure fallback and chronic problem-list ids come from stable facts (#4392)."""

from __future__ import annotations

import hashlib
from datetime import datetime

import pytest

from clinosim.modules.output.fhir_r4.conditions.conditions import _build_conditions
from clinosim.modules.output.fhir_r4.conditions.primary_ref import (
    chronic_condition_id,
    chronic_condition_ids,
    chronic_condition_key,
    primary_condition_ref_from_codes,
)
from clinosim.modules.output.fhir_r4.labs.service_request import (
    _order_to_sr_structural_key,
    build_panel_counter,
    order_to_sr_id,
)
from clinosim.modules.output.fhir_r4.procedures.procedures import (
    _build_procedure,
    procedure_occurrences,
    procedure_structural_key,
)
from clinosim.types.encounter import Order, OrderStatus, OrderType

pytestmark = pytest.mark.unit

_T = datetime(2026, 6, 29, 8, 5)


def _order(order_id: str, panel_key: str = "CBC", enc: str = "enc1", when: datetime = _T) -> Order:
    return Order(
        order_id=order_id,
        encounter_id=enc,
        patient_id="pt1",
        order_type=OrderType.LAB,
        order_code="6690-2",
        display_name="WBC",
        ordered_datetime=when,
        ordered_by="doc1",
        status=OrderStatus.PLACED,
        panel_key=panel_key,
    )


# === Panel ServiceRequest ===


def test_panel_key_is_a_hash_of_the_sorted_member_order_ids() -> None:
    orders = [_order("O2"), _order("O1"), _order("O3")]
    counter = build_panel_counter(orders)
    digest = hashlib.sha256(b"O1|O2|O3").hexdigest()[:12]
    assert _order_to_sr_structural_key(orders[0], counter) == f"enc1-CBC-{digest}"


def test_panel_id_does_not_depend_on_another_panel_of_the_encounter() -> None:
    """A panel of the same key ordered earlier must not rename a later one."""
    later = [_order(f"L{i}", when=datetime(2026, 7, 2, 8, 5)) for i in range(3)]
    alone = order_to_sr_id(later[0], build_panel_counter(later))
    earlier = [_order(f"E{i}", when=datetime(2026, 6, 20, 8, 5)) for i in range(3)]
    with_earlier = order_to_sr_id(later[0], build_panel_counter(earlier + later))
    assert alone == with_earlier


def test_panel_id_is_independent_of_member_input_order() -> None:
    orders = [_order("O1"), _order("O2"), _order("O3")]
    a = order_to_sr_id(orders[0], build_panel_counter(orders))
    b = order_to_sr_id(orders[0], build_panel_counter(list(reversed(orders))))
    assert a == b


# === CIF-procedure fallback ===


def _proc(**kw: object) -> dict:
    base: dict = {
        "procedure_id": "",
        "encounter_id": "ENC-1",
        "procedure_type": "cholecystectomy",
        "procedure_code": "47562",
        "start_datetime": "2026-06-15T09:00:00",
        "end_datetime": "2026-06-15T11:00:00",
    }
    base.update(kw)
    return base


def test_procedure_fallback_key_is_scope_code_and_start_time() -> None:
    assert procedure_structural_key(_proc(), "P1", 7) == "ENC-1-47562-20260615T090000"


def test_procedure_fallback_key_uses_patient_without_encounter() -> None:
    assert procedure_structural_key(_proc(encounter_id=""), "P1", 7) == "P1-47562-20260615T090000"


def test_procedure_fallback_key_does_not_depend_on_position() -> None:
    assert procedure_structural_key(_proc(), "P1", 0) == procedure_structural_key(_proc(), "P1", 9)


def test_identical_fallback_procedures_are_ranked_not_positioned() -> None:
    procs = [_proc(), _proc(), _proc(procedure_code="12345")]
    ranks = procedure_occurrences(procs, "P1")
    assert ranks == [0, 1, 0]
    keys = [procedure_structural_key(p, "P1", i, occurrence=r) for i, (p, r) in enumerate(zip(procs, ranks))]
    assert keys[1] == keys[0] + "-n1"
    assert len(set(keys)) == 3


def test_procedure_with_its_own_id_keeps_its_key() -> None:
    assert procedure_structural_key(_proc(procedure_id="PROC-9"), "P1", 3) == "ENC-1-PROC-9"


def test_built_procedure_id_is_stable_when_another_procedure_is_inserted_before() -> None:
    a = _build_procedure(_proc(), "P1", 0, "US")
    b = _build_procedure(_proc(), "P1", 5, "US")
    assert a["id"] == b["id"]


# === Chronic problem-list Condition ===


def test_chronic_key_is_patient_and_code() -> None:
    assert chronic_condition_key("P1", "I10") == "chronic-P1-I10"
    assert chronic_condition_key("P1", "I10", 1) == "chronic-P1-I10-n1"


def test_chronic_ids_ignore_list_position() -> None:
    before = chronic_condition_ids("P1", ["I10", "E11.9"])
    after = chronic_condition_ids("P1", ["J44.9", "I10", "E11.9"])
    assert after[1:] == before
    assert before[0] == chronic_condition_id("P1", "I10")


def test_same_code_twice_is_ranked() -> None:
    ids = chronic_condition_ids("P1", ["I10", "I10"])
    assert ids[0] == chronic_condition_id("P1", "I10") and ids[1] == chronic_condition_id("P1", "I10", 1)


def test_primary_reference_follows_the_code_not_the_index() -> None:
    ref = primary_condition_ref_from_codes("I50.9", ["J44.9", "I25.9", "I50.5"], "P1", "ENC-1")
    assert ref == chronic_condition_id("P1", "I50.5")


def _patient_with(chronic: list[str]) -> dict:
    return {
        "patient": {"patient_id": "P1", "sex": "F", "chronic_conditions": chronic},
        "encounters": [
            {
                "encounter_id": "ENC-1",
                "admission_datetime": "2026-05-12T08:00:00",
                "discharge_datetime": "2026-05-19T14:00:00",
                "encounter_type": "inpatient",
                "attending_physician_id": "S1",
                "severity": "moderate",
            }
        ],
        "clinical_diagnosis": {"discharge_diagnosis_code": "S72"},
    }


def test_emitted_chronic_condition_id_survives_an_earlier_insertion() -> None:
    def ids(chronic: list[str]) -> dict[str, str]:
        res = _build_conditions(_patient_with(chronic), "P1", country="US")
        out = {}
        for r in res:
            if r["category"][0]["coding"][0]["code"] == "problem-list-item":
                out[r["code"]["coding"][0]["code"]] = r["id"]
        return out

    base = ids(["I25.9", "I10"])
    grown = ids(["J44.9", "I25.9", "I10"])
    assert len(base) == 2
    for code, cid in base.items():
        assert grown[code] == cid
