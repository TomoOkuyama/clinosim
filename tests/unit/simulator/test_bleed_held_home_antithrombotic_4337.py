"""A home antithrombotic an intracranial bleed held is not resumed at discharge (Issue #4337).

The hemorrhagic transformation of a cerebral infarction holds every running anticoagulant and
antiplatelet (``hold_antithrombotics``, Issue #4295). A held home anticoagulant got the decision
of a held home anticoagulant after any bleed (Issue #3896): still on the discharge prescription
and marked ``reconciliation: "resumed"``, three days after the brain bleed. The hold action now
declares a discharge hold in ``complication_actions.yaml`` (``discharge_hold``): a home
anticoagulant or antiplatelet its stop marker held is left off the discharge prescription and
logged as a discharge hold (``DISCHARGE_BLEED_WITHHOLD_RULE``) with the reason the action names,
the write-back of the stay records it as a held medication (reason ``BLEED_HOLD_REASON``), and no
rule restarts it by a number of days: the 2022 AHA/ASA guideline whose timing the intracerebral
hemorrhage protocol uses is limited to spontaneous intracerebral hemorrhage. The other bleed
holds (``hold_anticoagulation``) keep the "resumed" decision.
"""

from __future__ import annotations

import dataclasses
from datetime import date, datetime, timedelta

import numpy as np
import pytest

from clinosim import fired_counters
from clinosim.locale.i18n import t
from clinosim.modules._shared import DISCHARGE_BLEED_WITHHOLD_RULE
from clinosim.modules.clinical_course.complication_actions import (
    discharge_held_antithrombotics,
    load_complication_action_rules,
    stop_action_of_marker,
)
from clinosim.modules.clinical_course.complication_handlers.stop_orders import complication_stop_orders
from clinosim.modules.disease.discharge_holds import is_resumption_due
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.document.narrative.context import build_prior_safety_holds
from clinosim.modules.order.stop_marker import STOP_REASON_COMPLICATION_HOLD
from clinosim.modules.output.cif_writer import cif_record_dict
from clinosim.simulator.discharge_rx import _log_discharge_hold, build_discharge_rx
from clinosim.simulator.helpers import _deactivate_to_layer1
from clinosim.types.complication_discharge import ComplicationDischargeEffects
from clinosim.types.encounter import Encounter, EncounterType, Order, OrderStatus, OrderType, PrescriptionRecord
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import BLEED_HOLD_REASON, HomeMedication, PatientProfile
from clinosim.types.population import PersonRecord
from tests.unit.modules.clinical_course.test_complication_stop_orders_4184 import _FakeContext

pytestmark = pytest.mark.unit

_ADMIT = datetime(2024, 6, 15, 14, 0)
_ONSET = datetime(2024, 6, 19, 13, 0)
_DISCHARGE = datetime(2024, 6, 22, 11, 0)
_REASON_KEY = "intracranial_hemorrhage_during_stay"


def _order(order_id: str, name: str, drug_id: str) -> Order:
    return Order(
        order_id=order_id,
        route="PO",
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name=name,
        drug_id=drug_id,
        status=OrderStatus.PLACED,
        ordered_datetime=datetime(2024, 6, 15, 18, 0),
    )


def _markers(orders: list[Order], action: str) -> list[Order]:
    """The stop markers ``action`` writes for the running ``orders`` (the real writer)."""
    ctx = _FakeContext(orders=list(orders), country="us")
    return complication_stop_orders(ctx, 4, "hemorrhagic_transformation", action, _ONSET)


# --- the decision per hold action (complication_actions.yaml) ---


def test_only_the_intracranial_hold_declares_a_discharge_hold() -> None:
    stops = load_complication_action_rules().stop_actions
    assert stops["hold_antithrombotics"].discharge_hold == _REASON_KEY
    assert stops["hold_anticoagulation"].discharge_hold is None, "the other bleeds keep 'resumed' (Issue #3896)"
    assert [name for name, spec in stops.items() if spec.discharge_hold] == ["hold_antithrombotics"]
    for lang in ("en", "ja"):
        assert t(f"order_intent.{_REASON_KEY}", lang) != f"order_intent.{_REASON_KEY}"


def test_a_marker_names_the_stop_action_that_wrote_it() -> None:
    """Read from the marker's structured field, not from its intent text."""
    warfarin = _order("ORD-E1-ADM-M01", "Warfarin", "warfarin")
    (held,) = _markers([warfarin], "hold_antithrombotics")
    assert held.stop_action == "hold_antithrombotics"
    assert stop_action_of_marker(held) == "hold_antithrombotics"
    assert stop_action_of_marker(dataclasses.replace(held, clinical_intent="reworded")) == "hold_antithrombotics"
    (other,) = _markers([warfarin], "hold_anticoagulation")
    assert stop_action_of_marker(other) == "hold_anticoagulation"
    assert stop_action_of_marker(warfarin) is None, "not a stop marker"
    assert stop_action_of_marker(dataclasses.replace(held, stop_action="")) is None, "a marker of no stop action"


def test_the_drugs_an_intracranial_hold_keeps_off_the_discharge() -> None:
    warfarin = _order("ORD-E1-ADM-M01", "Warfarin", "warfarin")
    aspirin = _order("ORD-E1-ADM-M02", "Aspirin", "aspirin")
    held = [warfarin, aspirin, *_markers([warfarin, aspirin], "hold_antithrombotics")]
    assert discharge_held_antithrombotics(held) == [("Warfarin", _REASON_KEY), ("Aspirin", _REASON_KEY)]
    other_bleed = [warfarin, *_markers([warfarin], "hold_anticoagulation")]
    assert discharge_held_antithrombotics(other_bleed) == []


def test_the_stop_action_is_not_written_to_cif() -> None:
    """Simulator-internal: the CIF record of a marker has no ``stop_action`` key."""
    warfarin = _order("ORD-E1-ADM-M01", "Warfarin", "warfarin")
    record = CIFPatientRecord(
        patient=PatientProfile(patient_id="P1"), orders=[warfarin, *_markers([warfarin], "hold_antithrombotics")]
    )
    orders = cif_record_dict(record)["orders"]
    assert len(orders) == 2 and all("stop_action" not in o for o in orders)
    assert orders[1]["stop_reason"] == STOP_REASON_COMPLICATION_HOLD, "the CIF stop fields are kept"


# --- the discharge prescription ---


def _home_patient(patient_factory, drug: str) -> PatientProfile:
    """A patient with atrial fibrillation who takes ``drug`` at home (on the activator's
    baseline list too, as a derived home medication is)."""
    return patient_factory(
        current_meds=[drug],
        chronic_icds=["I48"],
        baseline_chronic_medications=[HomeMedication(drug_name=drug, dose="3mg" if drug == "Warfarin" else "100mg")],
    )


def _stroke_rx(patient: PatientProfile, drug: str, *, intracranial: bool):
    held_anticoagulants = (drug,) if drug == "Warfarin" else ()
    effects = ComplicationDischargeEffects(
        held_anticoagulants=held_anticoagulants,
        held_antithrombotics=(drug,),
        discharge_held=((drug, _REASON_KEY),) if intracranial else (),
    )
    return build_discharge_rx(
        patient,
        "cerebral_infarction",
        load_disease_protocol("cerebral_infarction"),
        "PR-1",
        _ADMIT,
        np.random.default_rng(0),
        encounter_id="E1",
        country_key="us",
        severity="moderate",
        discharge_datetime=_DISCHARGE,
        ordered_drugs=(drug, "Atorvastatin"),
        complication_effects=effects,
    )


@pytest.mark.parametrize("drug", ["Warfarin", "Aspirin"])
def test_a_home_antithrombotic_an_intracranial_bleed_held_is_held_at_discharge(patient_factory, drug) -> None:
    patient = _home_patient(patient_factory, drug)
    fired_counters.reset()
    rx = _stroke_rx(patient, drug, intracranial=True)
    assert fired_counters.snapshot().get("discharge.hold.bleed.home_medication") == 1
    fired_counters.reset()
    assert drug not in [it["drug_name"] for it in rx.items]
    assert not [it for it in rx.items if it.get("reconciliation") == "resumed"]
    (hold,) = [e for e in patient.safety_skip_log if e.event_type == "hold"]
    assert (hold.candidate_drug, hold.verdict.rule_id, hold.timestamp) == (
        drug,
        DISCHARGE_BLEED_WITHHOLD_RULE,
        _DISCHARGE.isoformat(),
    )
    assert hold.active_conflict == t(f"order_intent.{_REASON_KEY}", "en")
    assert hold.active_conflict_ja == t(f"order_intent.{_REASON_KEY}", "ja")


def test_a_home_anticoagulant_another_bleed_held_is_still_resumed(patient_factory) -> None:
    """Unchanged (Issue #3896): the hold of ``hold_anticoagulation`` declares no discharge hold."""
    patient = _home_patient(patient_factory, "Warfarin")
    rx = _stroke_rx(patient, "Warfarin", intracranial=False)
    (warfarin,) = [it for it in rx.items if it["drug_name"] == "Warfarin"]
    assert warfarin["reconciliation"] == "resumed"
    assert not [e for e in patient.safety_skip_log if e.event_type == "hold"]


# --- the held medication on the person ---

_WARFARIN = HomeMedication(drug_name="Warfarin", dose="3mg", route="PO", frequency="daily")
_ATORVASTATIN = {"drug_name": "Atorvastatin", "dose": "40mg", "route": "PO", "frequency": "daily", "duration_days": 28}


def _write_back(person: PersonRecord) -> PatientProfile:
    """Write back a stay whose discharge left the home warfarin off for the intracranial bleed
    and logged the stroke plan's edoxaban (not a home medication) under the same rule."""
    patient = PatientProfile(patient_id=person.person_id, current_medications=[_WARFARIN])
    for drug, key in (("Warfarin", _REASON_KEY), ("Edoxaban", "held_antithrombotic_not_restarted")):
        _log_discharge_hold(
            patient,
            encounter_id="E1",
            held_drug_name=drug,
            held_drug_name_ja=drug,
            hold_reason=t(f"order_intent.{key}", "en"),
            hold_reason_ja=t(f"order_intent.{key}", "ja"),
            timestamp=_DISCHARGE,
            rule_id=DISCHARGE_BLEED_WITHHOLD_RULE,
        )
    record = CIFPatientRecord(
        patient=patient,
        encounters=[
            Encounter(
                encounter_id="E1",
                patient_id=patient.patient_id,
                encounter_type=EncounterType.INPATIENT,
                admission_datetime=_ADMIT,
                discharge_datetime=_DISCHARGE,
            )
        ],
        discharge_prescription=PrescriptionRecord(
            prescription_id="RX-T",
            patient_id=patient.patient_id,
            prescriber_id="PR",
            issue_datetime=_ADMIT,
            items=[_ATORVASTATIN],
        ),
        home_medications_at_admission=[_WARFARIN],
    )
    _deactivate_to_layer1(person, record, "cerebral_infarction", patient_cache={(person.person_id, 2024): patient})
    return patient


def _person() -> PersonRecord:
    return PersonRecord(
        person_id="T-4337",
        household_id="HH-T-4337",
        age=74,
        sex="M",
        date_of_birth=date(1950, 1, 1),
        family_name="Test",
        given_name="Patient",
        chronic_conditions=["I48"],
        current_medications=[_WARFARIN],
    )


def test_the_held_home_drug_is_a_held_medication_no_rule_restarts() -> None:
    person = _person()
    _write_back(person)
    (hold,) = person.held_medications
    assert hold.medication == _WARFARIN
    assert (hold.reason, hold.hold_date, hold.admission_date, hold.encounter_id) == (
        BLEED_HOLD_REASON,
        _DISCHARGE.date(),
        _ADMIT.date(),
        "E1",
    )
    assert (hold.reason_text, hold.reason_text_ja) == (
        t(f"order_intent.{_REASON_KEY}", "en"),
        t(f"order_intent.{_REASON_KEY}", "ja"),
    )
    assert [m.drug_name for m in person.current_medications] == ["Atorvastatin"]
    # No number of days restarts it: the timing of the intracerebral hemorrhage protocol
    # (49 days) is not read for a hemorrhagic transformation; a follow-up decides.
    ich = dataclasses.replace(hold, reason="hemorrhagic_stroke")
    assert is_resumption_due(ich, _ADMIT.date() + timedelta(days=49), ["I48"], creatinine=None), (
        "the protocol's rule, for contrast"
    )
    for days in (49, 120, 365):
        assert not is_resumption_due(hold, _ADMIT.date() + timedelta(days=days), ["I48"], creatinine=None)


def test_a_later_years_visit_states_the_hold_without_the_stays_log() -> None:
    person = _person()
    _write_back(person)
    patient = {"held_medications": [vars(h) | {"medication": vars(h.medication)} for h in person.held_medications]}
    patient["safety_skip_log"] = []
    (hold,) = build_prior_safety_holds(patient, {"encounter_id": "ENC-OPD"})
    assert (hold["drug"], hold["reason"], hold["reason_ja"], hold["hold_date"]) == (
        "Warfarin",
        t(f"order_intent.{_REASON_KEY}", "en"),
        t(f"order_intent.{_REASON_KEY}", "ja"),
        _DISCHARGE.date().isoformat(),
    )
