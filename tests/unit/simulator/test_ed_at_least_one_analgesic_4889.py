"""Issue #4889: a painful-injury ED visit always gets at least one analgesic.

Each analgesic of the order set used to be drawn on its own, so a rib-fracture
visit had no analgesic about 7% of the time. An ``at_least_one`` group on the
treatment entries keeps the independent draws and, when none of the group was
ordered, adds one member chosen by its relative weight from a stream seeded by
the encounter id, so the visit stream and the other visits do not shift.
"""

from __future__ import annotations

import copy
from datetime import datetime

import pytest

from clinosim import determinism
from clinosim.codes.drugs import is_same_drug
from clinosim.modules.encounter.protocol import (
    EncounterConditionProtocol,
    load_all_encounter_conditions,
    load_encounter_condition,
)
from clinosim.simulator import emergency
from clinosim.types.encounter import Encounter, OrderType

pytestmark = pytest.mark.unit

_VISIT = datetime(2026, 3, 2, 10, 0)
# ED visit types whose complaint is pain or a painful injury.
PAIN_CONDITIONS = (
    "rib_fracture",
    "ankle_sprain",
    "wrist_fracture",
    "shoulder_dislocation",
    "low_back_pain",
    "renal_colic",
    "traffic_accident_minor",
    "minor_burn",
    "elderly_fall",
    "concussion",
    "migraine",
    "abdominal_pain_nonspecific",
    "minor_laceration",
    "chemical_exposure",
    "animal_bite",
)


def _orders(patient, country: str, protocol: dict, i: int, rng=None) -> list:
    encounter = Encounter(encounter_id=f"ENC-4889-{i}", patient_id=patient.patient_id, admission_datetime=_VISIT)
    return emergency._ed_treatment_orders(
        patient, protocol, _VISIT, encounter, country, "x", ["M54.5"], rng or determinism.default_rng(i)
    )


def _analgesic_names(protocol: dict, country: str) -> set[str]:
    slot = country.lower()
    names: set[str] = set()
    for tx in protocol["treatment"]:
        if tx.get("at_least_one") == "analgesic":
            names.add((tx.get("locale_name") or {}).get(slot) or tx["name"])
    return names


@pytest.mark.parametrize("country", ["US", "JP"])
@pytest.mark.parametrize("condition", PAIN_CONDITIONS)
def test_every_pain_visit_orders_an_analgesic(patient_factory, condition: str, country: str) -> None:
    protocol = load_encounter_condition(condition)
    expected = _analgesic_names(protocol, country)
    assert expected, f"{condition} declares no at_least_one: analgesic group"
    patient = patient_factory(age=40)
    for i in range(150):
        meds = [o.display_name for o in _orders(patient, country, protocol, i) if o.order_type == OrderType.MEDICATION]
        assert any(is_same_drug(m, e) for m in meds for e in expected), (condition, country, i, meds)


def test_group_adds_a_member_when_no_draw_succeeds(patient_factory) -> None:
    protocol = copy.deepcopy(load_encounter_condition("rib_fracture"))
    for tx in protocol["treatment"]:
        if tx.get("at_least_one"):
            tx["probability"] = 0.0
    picked = {
        o.display_name
        for i in range(120)
        for o in _orders(patient_factory(age=40), "US", protocol, i)
        if o.order_type == OrderType.MEDICATION
    }
    assert len(picked) > 1  # the choice among members stays random, by weight
    assert all(any(is_same_drug(p, e) for e in _analgesic_names(protocol, "US")) for p in picked)


def test_group_does_not_consume_the_visit_stream(patient_factory) -> None:
    protocol = copy.deepcopy(load_encounter_condition("rib_fracture"))
    for tx in protocol["treatment"]:
        if tx.get("at_least_one"):
            tx["probability"] = 0.0
    ungrouped = copy.deepcopy(protocol)
    for tx in ungrouped["treatment"]:
        tx.pop("at_least_one", None)
    patient = patient_factory(age=40)
    rng_a, rng_b = determinism.default_rng(5), determinism.default_rng(5)
    grouped_orders = _orders(patient, "US", protocol, 1, rng_a)
    _orders(patient, "US", ungrouped, 1, rng_b)
    assert rng_a.random() == rng_b.random()
    assert any(o.order_type == OrderType.MEDICATION for o in grouped_orders)


def test_same_visit_gets_the_same_member(patient_factory) -> None:
    protocol = load_encounter_condition("rib_fracture")
    patient = patient_factory(age=40)
    a = [o.display_name for o in _orders(patient, "US", protocol, 7)]
    b = [o.display_name for o in _orders(patient, "US", protocol, 7)]
    assert a == b


def test_every_condition_declaring_a_group_is_in_the_pain_list() -> None:
    declaring = {
        c
        for c, spec in load_all_encounter_conditions().items()
        if any(tx.get("at_least_one") for tx in (spec.get("treatment") or []))
    }
    assert declaring == set(PAIN_CONDITIONS)


def test_schema_accepts_the_field() -> None:
    assert "at_least_one" in EncounterConditionProtocol.model_json_schema()["$defs"]["_Treatment"]["properties"]
