"""The stay's intracranial-bleed hold blocks a later anticoagulant and holds at discharge (Issue #4457).

A stop whose action keeps its hold at discharge (``hold_antithrombotics``, the hemorrhagic
transformation of a cerebral infarction) records the stay's bleed hold once, whether a complication
or a course archetype's stop (the ``sudden_deterioration`` day-2 decline, Issue #4429) wrote it and
whether or not a running order was there to hold. A complication's treatment of a held class
ordered after it (the heparin of a deep vein thrombosis on a later day) is not ordered and is
recorded as withheld for the intracranial hemorrhage; the discharge prescription gives no
antithrombotic of the stroke plan and leaves a home medication of a held class off with the
intracranial reason, even when no order of it was held. A modelling choice: no anticoagulant or
antiplatelet for the rest of the stay, the decision at follow-up.
"""

from __future__ import annotations

from datetime import timedelta

import numpy as np
import pytest

from clinosim.codes.drugs import drug_classes
from clinosim.locale.i18n import t
from clinosim.modules._shared import COMPLICATION_ANTICOAGULATION_WITHHELD_RULE, DISCHARGE_BLEED_WITHHOLD_RULE
from clinosim.modules.clinical_course.complication_handlers import complication_discharge_effects
from clinosim.modules.clinical_course.complication_labels import complication_label
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.simulator import daily_loop as dl
from clinosim.simulator.discharge_rx import build_discharge_rx
from clinosim.types.encounter import OrderType
from clinosim.types.patient import HomeMedication, PatientProfile
from tests.unit.simulator.test_complication_treatment_3864 import ADMIT, DAY, _fire, _run, _stay

pytestmark = pytest.mark.unit

_DISCHARGE = ADMIT + timedelta(days=12)
_DECLINE = load_disease_protocol("cerebral_infarction").course_archetypes["sudden_deterioration"][
    "treatment_modifications"
]["day_2"]


def _stay_run(country: str):  # type: ignore[no-untyped-def]
    stay, run = _stay(country), _run(creatinine=0.9)
    run.bleed_hold = None
    return stay, run


def _antithrombotic_orders(run) -> list[str]:  # type: ignore[no-untyped-def]
    return [
        o.order_id
        for o in run.orders
        if o.order_type == OrderType.MEDICATION
        and not o.display_name.startswith("DISCONTINUE:")
        and {"anticoagulant", "antiplatelet"} & set(drug_classes(o.drug_id or o.display_name))
    ]


def _withholds(stay) -> list:  # type: ignore[no-untyped-def]
    return [e for e in stay.patient.safety_skip_log if e.verdict.rule_id == COMPLICATION_ANTICOAGULATION_WITHHELD_RULE]


@pytest.mark.parametrize("country", ["us", "japan"])
def test_a_dvt_after_the_archetype_bleed_stop_starts_no_anticoagulant(monkeypatch, country: str) -> None:
    """Nothing ran to hold on day 2: the decline still records the hold, and the DVT of day 4
    is recorded as withheld for the intracranial hemorrhage instead of being treated."""
    stay, run = _stay_run(country)
    dl._stop_archetype_medications(stay, run, 2, _DECLINE)
    assert run.orders == [], "no order ran to hold"
    _fire(monkeypatch, stay, run)
    assert _antithrombotic_orders(run) == []
    (entry,) = _withholds(stay)
    assert entry.event_type == "hold"
    dvt = complication_label("dvt", "en") or "dvt"
    assert entry.active_conflict == t(
        "safety_text.anticoagulant_withheld_for_intracranial_hemorrhage", "en", complication=dvt
    )


def test_an_archetype_stop_naming_no_action_does_not_block_the_dvt(monkeypatch) -> None:
    stay, run = _stay_run("us")
    dl._stop_archetype_medications(stay, run, 2, {"stop": list(_DECLINE["stop"])})
    _fire(monkeypatch, stay, run)
    assert _antithrombotic_orders(run), "the DVT is treated"
    assert _withholds(stay) == []


def test_a_dvt_before_the_bleed_is_treated(monkeypatch) -> None:
    """The hold rules out what is ordered from its time on, not what came before it."""
    stay, run = _stay_run("us")
    dl._stop_archetype_medications(stay, run, DAY + 2, _DECLINE)
    _fire(monkeypatch, stay, run)
    assert _antithrombotic_orders(run), "the DVT of day 4 precedes the hold of day 6"


def test_the_hemorrhagic_transformation_records_the_hold_without_a_running_order(monkeypatch) -> None:
    """A bleed before the stroke plan's aspirin holds nothing, yet a DVT of the same day is
    withheld through the stay's hold."""
    stay, run = _stay_run("us")
    _fire(monkeypatch, stay, run, name="hemorrhagic_transformation", actions=("hold_antithrombotics",))
    assert run.orders == []
    _fire(monkeypatch, stay, run)
    assert _antithrombotic_orders(run) == []
    assert len(_withholds(stay)) == 1


def _discharge(patient: PatientProfile, run, protocol: str = "cerebral_infarction"):  # type: ignore[no-untyped-def]
    effects = complication_discharge_effects(
        run.orders,
        patient,
        "us",
        discharge_datetime=_DISCHARGE,
        weight_kg=70.0,
        active_drugs=[],
        bleed_hold=run.bleed_hold,
    )
    return build_discharge_rx(
        patient,
        protocol,
        load_disease_protocol(protocol),
        "PR-1",
        ADMIT,
        np.random.default_rng(0),
        encounter_id="E1",
        country_key="us",
        severity="moderate",
        discharge_datetime=_DISCHARGE,
        ordered_drugs=[o.display_name for o in run.orders],
        complication_effects=effects,
    )


def _antithrombotic_items(rx) -> list[str]:  # type: ignore[no-untyped-def]
    names = [str(it["drug_name"]) for it in rx.items]
    return [n for n in names if {"anticoagulant", "antiplatelet"} & set(drug_classes(n))]


def test_no_antithrombotic_at_discharge_after_a_bleed_that_held_nothing(monkeypatch, patient_factory) -> None:
    """The case of a hemorrhagic transformation before the plan's aspirin: no hold marker was
    written, and the discharge still gives no aspirin."""
    stay, run = _stay_run("us")
    _fire(monkeypatch, stay, run, name="hemorrhagic_transformation", actions=("hold_antithrombotics",))
    rx = _discharge(patient_factory(patient_id="P1", age=74), run)
    assert _antithrombotic_items(rx) == []


def test_without_a_bleed_the_plan_gives_its_aspirin(patient_factory) -> None:
    """Control: the same discharge without the hold carries the plan's antithrombotic."""
    _stay_ignored, run = _stay_run("us")
    rx = _discharge(patient_factory(patient_id="P1", age=74), run)
    assert _antithrombotic_items(rx)


def test_a_home_antithrombotic_no_order_held_is_left_off_with_the_intracranial_reason(patient_factory) -> None:
    """The decline held nothing (the home aspirin was not ordered in hospital); the home drug
    is not continued at discharge and its hold states the intracranial bleed."""
    stay, run = _stay_run("us")
    dl._stop_archetype_medications(stay, run, 2, _DECLINE)
    patient = patient_factory(
        patient_id="P1",
        age=74,
        current_meds=["Aspirin"],
        baseline_chronic_medications=[HomeMedication(drug_name="Aspirin", dose="100mg")],
    )
    rx = _discharge(patient, run)
    assert _antithrombotic_items(rx) == []
    (hold,) = [e for e in patient.safety_skip_log if e.event_type == "hold" and e.candidate_drug == "Aspirin"]
    assert hold.verdict.rule_id == DISCHARGE_BLEED_WITHHOLD_RULE
    assert hold.active_conflict == t("order_intent.intracranial_hemorrhage_during_stay", "en")
    assert hold.active_conflict_ja == t("order_intent.intracranial_hemorrhage_during_stay", "ja")


# --- the stroke plan in the stay ---


def _stroke_plan_run(country: str, decline: dict):  # type: ignore[no-untyped-def]
    """A stroke stay with atrial fibrillation whose plan runs days 1 to 10 around the day-2 stop."""
    from clinosim.types.patient import ChronicCondition

    stay, run = _stay_run(country)
    stay.protocol = load_disease_protocol("cerebral_infarction")
    stay.disease_id = "cerebral_infarction"
    stay.patient.chronic_conditions = [ChronicCondition(code="I48.91")]
    for day in range(1, 11):
        if day == 2:
            dl._stop_archetype_medications(stay, run, day, decline)
        dl._apply_antithrombotic_plan(stay, run, day)
    return run


@pytest.mark.parametrize("country", ["us", "japan"])
def test_the_stroke_plan_starts_no_antithrombotic_after_the_decline(country: str) -> None:
    run = _stroke_plan_run(country, _DECLINE)
    hold = run.bleed_hold
    assert hold is not None
    later = [
        o.order_id
        for o in run.orders
        if o.ordered_datetime >= hold.hold_datetime and o.order_id in set(_antithrombotic_orders(run))
    ]
    assert later == []


@pytest.mark.parametrize("country", ["us", "japan"])
def test_without_the_stop_action_the_plan_goes_on(country: str) -> None:
    """Control: the plan of the same stay places its agents after day 2."""
    run = _stroke_plan_run(country, {"stop": list(_DECLINE["stop"])})
    day_2 = ADMIT + timedelta(days=2, hours=10)
    assert [o for o in run.orders if o.ordered_datetime >= day_2 and o.order_id in set(_antithrombotic_orders(run))]


# --- the day loop's placement gate (Issue #4385) reads the same hold ---


def _day_loop_order(drug: str, day: int, country: str = "us"):  # type: ignore[no-untyped-def]
    from clinosim.modules.order.engine import protocol_medication_orders

    return protocol_medication_orders(
        {"drug_id": drug, "dose": "100mg PO daily" if drug == "aspirin" else "5mg PO daily"},
        order_id=f"ORD-E1-START-D{day}-{drug}",
        encounter_id="E1",
        patient_id="P1",
        country=country,
        ordered_datetime=dl.loop_day_order_time(ADMIT, day),
        ordered_by="DR1",
    )


def test_the_archetype_hold_is_timed_on_the_loop_day_clock() -> None:
    stay, run = _stay_run("us")
    dl._stop_archetype_medications(stay, run, 2, _DECLINE)
    assert run.bleed_hold is not None
    assert run.bleed_hold.hold_datetime == dl.loop_day_order_time(ADMIT, 2)


@pytest.mark.parametrize("drug", ["aspirin", "warfarin"])
def test_the_day_loop_places_no_antithrombotic_after_the_archetype_hold(drug: str) -> None:
    """Nothing ran to hold, so no marker exists: the placement gate reads the stay's hold."""
    stay, run = _stay_run("us")
    dl._stop_archetype_medications(stay, run, 2, _DECLINE)
    placed = dl._place_medication_orders(stay, run, _day_loop_order(drug, 4))
    assert placed == []
    assert _antithrombotic_orders(run) == []


def test_the_day_loop_does_not_restart_a_drug_the_archetype_held() -> None:
    """The archetype's marker of the running warfarin is not a complication marker; the stay's
    hold still keeps the drug from being placed again."""
    stay, run = _stay_run("us")
    (running,) = _day_loop_order("warfarin", 1)
    run.orders.append(running)
    dl._stop_archetype_medications(stay, run, 2, _DECLINE)
    assert dl._place_medication_orders(stay, run, _day_loop_order("warfarin", 5)) == []


def test_without_the_hold_the_day_loop_places_the_antithrombotic() -> None:
    stay, run = _stay_run("us")
    dl._stop_archetype_medications(stay, run, 2, {"stop": list(_DECLINE["stop"])})
    assert dl._place_medication_orders(stay, run, _day_loop_order("aspirin", 4))
