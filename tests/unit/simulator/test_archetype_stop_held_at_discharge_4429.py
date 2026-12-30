"""A home antithrombotic the stroke's sudden decline stopped is held at discharge (Issue #4429).

The ``sudden_deterioration`` course of a cerebral infarction stops every antithrombotic on day 2
(``treatment_modifications.day_2.stop``, ``archetype_switch`` stop markers) with the workup of a
hemorrhagic transformation (a stat head CT, coagulation tests, a type and screen, a neurosurgical
consult for the hemorrhagic transformation). The discharge prescription did not read that stop:
the home warfarin was continued as if nothing had happened, with no reconciliation mark and no
hold logged. The archetype's stop now names the stop action it performs (``stop_action:
hold_antithrombotics``, the action of the hemorrhagic transformation complication), so its
markers carry the action (``Order.stop_action``) and the discharge decision of Issue #4337
applies: the home drug is left off the discharge prescription and logged with the
intracranial-bleed reason. An archetype stop that names no action is read as before.
"""

from __future__ import annotations

from datetime import timedelta

import numpy as np
import pytest

from clinosim.datafiles import load_data_yaml
from clinosim.locale.i18n import t
from clinosim.modules._shared import DISCHARGE_BLEED_WITHHOLD_RULE
from clinosim.modules.clinical_course.complication_actions import (
    discharge_held_antithrombotics,
    held_antithrombotics,
    load_complication_action_rules,
    stop_action_of_marker,
)
from clinosim.modules.clinical_course.complication_handlers import complication_discharge_effects
from clinosim.modules.disease.protocol import DiseaseProtocol, load_disease_protocol
from clinosim.modules.order import stop_marker as sm
from clinosim.modules.output.cif_writer import cif_record_dict
from clinosim.simulator import daily_loop as dl
from clinosim.simulator.discharge_rx import build_discharge_rx
from clinosim.types.encounter import Order, OrderStatus, OrderType
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import HomeMedication, PatientProfile
from tests.unit.simulator.test_complication_treatment_3864 import _DISEASES, ADMIT, _run, _stay

pytestmark = pytest.mark.unit

_DAY = 2
_DISCHARGE = ADMIT + timedelta(days=9)
_REASON_KEY = "intracranial_hemorrhage_during_stay"
_STOP_DAY_2 = load_disease_protocol("cerebral_infarction").course_archetypes["sudden_deterioration"][
    "treatment_modifications"
]["day_2"]


def _warfarin(order_id: str = "ORD-E1-ADM-M01") -> Order:
    return Order(
        order_id=order_id,
        encounter_id="E1",
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name="Warfarin",
        drug_id="warfarin",
        route="PO",
        ordered_datetime=ADMIT + timedelta(hours=4),
        status=OrderStatus.PLACED,
    )


def _stopped(mod: dict) -> list[Order]:
    """The stay's orders after the archetype's stop of ``mod`` on day 2 (the real writer)."""
    run = _run([_warfarin()])
    dl._stop_archetype_medications(_stay("us"), run, _DAY, mod)
    return run.orders


# --- the archetype's data ---


def test_the_sudden_decline_of_a_cerebral_infarction_is_the_bleed_hold() -> None:
    """The day-2 stop is a hemorrhagic transformation's: its workup and consult are a bleed's, and
    it stops the antiplatelets too, which a recurrent ischemic stroke would not."""
    assert _STOP_DAY_2["stop_action"] == "hold_antithrombotics"
    # Issue #4485: the unread consult of the day is kept under ``planned:`` at its path.
    planned = load_data_yaml(_DISEASES / "cerebral_infarction.yaml")["planned"]["course_archetypes"]
    planned_day_2 = planned["sudden_deterioration"]["treatment_modifications"]["day_2"]
    assert planned_day_2["evaluate"] == "neurosurgery_consult_for_hemorrhagic_transformation"
    assert {"Aspirin", "Clopidogrel", "Warfarin"} <= set(_STOP_DAY_2["stop"])


def _archetype_stop_actions() -> list[tuple[str, str, str, object]]:
    return [
        (path.stem, arch_name, day, mod["stop_action"])
        for path in sorted(_DISEASES.glob("*.yaml"))
        for arch_name, arch in (load_data_yaml(path).get("course_archetypes") or {}).items()
        for day, mod in ((arch or {}).get("treatment_modifications") or {}).items()
        if isinstance(mod, dict) and "stop_action" in mod
    ]


def test_every_archetype_stop_action_is_a_stop_action_with_a_stop_list() -> None:
    actions = load_complication_action_rules().stop_actions
    blocks = _archetype_stop_actions()
    assert ("cerebral_infarction", "sudden_deterioration", "day_2", "hold_antithrombotics") in blocks
    for disease, arch_name, day, action in blocks:
        assert action in actions, f"{disease}/{arch_name}/{day}: {action!r}"


def test_a_stop_action_without_a_stop_list_fails_at_load() -> None:
    data = load_disease_protocol("cerebral_infarction").model_dump()
    day = data["course_archetypes"]["sudden_deterioration"]["treatment_modifications"]["day_2"]
    del day["stop"]
    with pytest.raises(ValueError, match="stop_action"):
        DiseaseProtocol(**data)


def test_an_archetype_stop_naming_an_unknown_action_is_not_run() -> None:
    with pytest.raises(ValueError, match="hold_everything"):
        _stopped({"stop": ["Warfarin"], "stop_action": "hold_everything"})


# --- the markers ---


def test_the_archetype_marker_carries_the_stop_action() -> None:
    (marker,) = [o for o in _stopped(_STOP_DAY_2) if sm.is_stop_marker(o)]
    assert (marker.stop_reason, marker.stop_action) == (sm.STOP_REASON_ARCHETYPE_SWITCH, "hold_antithrombotics")
    assert stop_action_of_marker(marker) == "hold_antithrombotics"
    assert marker.order_id == "ORD-E1-STOP-D2-4-Warfarin", "the archetype marker's id is unchanged"


def test_the_marker_is_written_to_cif_as_before() -> None:
    orders = cif_record_dict(CIFPatientRecord(patient=PatientProfile(patient_id="P1"), orders=_stopped(_STOP_DAY_2)))[
        "orders"
    ]
    assert orders[1]["stop_reason"] == sm.STOP_REASON_ARCHETYPE_SWITCH
    assert all("stop_action" not in o for o in orders)


def test_the_archetype_hold_is_held_and_kept_at_discharge() -> None:
    orders = _stopped(_STOP_DAY_2)
    assert held_antithrombotics(orders) == ["Warfarin"]
    assert discharge_held_antithrombotics(orders) == [("Warfarin", _REASON_KEY)]


def test_an_archetype_stop_naming_no_action_is_not_a_bleed_hold() -> None:
    orders = _stopped({"stop": ["Warfarin"]})
    (marker,) = [o for o in orders if sm.is_stop_marker(o)]
    assert marker.stop_action == ""
    assert held_antithrombotics(orders) == []
    assert discharge_held_antithrombotics(orders) == []


def test_a_later_order_of_the_drug_ends_the_hold() -> None:
    orders = _stopped(_STOP_DAY_2)
    restarted = _warfarin("ORD-E1-MOD-D6-M01")
    restarted.ordered_datetime = ADMIT + timedelta(days=6)
    assert held_antithrombotics([*orders, restarted]) == []
    assert discharge_held_antithrombotics([*orders, restarted]) == []


# --- the discharge prescription ---


def _home_warfarin_patient(patient_factory) -> PatientProfile:
    return patient_factory(
        patient_id="P1",
        age=74,
        current_meds=["Warfarin"],
        chronic_icds=["I48"],
        baseline_chronic_medications=[HomeMedication(drug_name="Warfarin", dose="3mg")],
    )


def _discharge(patient: PatientProfile, orders: list[Order]):
    effects = complication_discharge_effects(
        orders, patient, "us", discharge_datetime=_DISCHARGE, weight_kg=70.0, active_drugs=["Warfarin"]
    )
    return build_discharge_rx(
        patient,
        "cerebral_infarction",
        load_disease_protocol("cerebral_infarction"),
        "PR-1",
        ADMIT,
        np.random.default_rng(0),
        encounter_id="E1",
        country_key="us",
        severity="moderate",
        discharge_datetime=_DISCHARGE,
        ordered_drugs=[o.display_name for o in orders],
        complication_effects=effects,
    )


def test_the_home_warfarin_the_decline_stopped_is_held_at_discharge(patient_factory) -> None:
    patient = _home_warfarin_patient(patient_factory)
    rx = _discharge(patient, _stopped(_STOP_DAY_2))
    assert "Warfarin" not in [it["drug_name"] for it in rx.items]
    (hold,) = [e for e in patient.safety_skip_log if e.event_type == "hold" and e.candidate_drug == "Warfarin"]
    assert (hold.verdict.rule_id, hold.timestamp) == (DISCHARGE_BLEED_WITHHOLD_RULE, _DISCHARGE.isoformat())
    assert hold.active_conflict == t(f"order_intent.{_REASON_KEY}", "en")
    assert hold.active_conflict_ja == t(f"order_intent.{_REASON_KEY}", "ja")


def test_the_stroke_plan_gives_no_antithrombotic_after_the_decline(patient_factory) -> None:
    """As after the hemorrhagic transformation complication (Issue #4294): the plan's
    anticoagulant for atrial fibrillation is not prescribed at discharge."""
    patient = _home_warfarin_patient(patient_factory)
    rx = _discharge(patient, _stopped(_STOP_DAY_2))
    names = [str(it["drug_name"]) for it in rx.items]
    assert not [n for n in names if {"anticoagulant", "antiplatelet"} & set(_classes(n))], names


def _classes(name: str) -> tuple[str, ...]:
    from clinosim.codes.drugs import drug_classes

    return tuple(drug_classes(name))


def test_without_the_stop_action_the_home_warfarin_is_continued_as_before(patient_factory) -> None:
    """The archetypes that name no action keep their discharge (control)."""
    patient = _home_warfarin_patient(patient_factory)
    rx = _discharge(patient, _stopped({"stop": ["Warfarin"]}))
    assert "Warfarin" in [it["drug_name"] for it in rx.items]
