"""No antithrombotic at discharge after an in-hospital bleed held it (Issue #4294).

A bleed complication (the hemorrhagic transformation of a cerebral infarction) holds the running
anticoagulants and antiplatelets with ``complication_hold`` stop markers (Issue #4295). The
discharge prescription is built before the post-stay step flips the held orders to stopped, and
it did not read the markers: the stroke plan prescribed its anticoagulant (or aspirin and
clopidogrel) again, and the anticoagulant a complication had started was continued. The
discharge now reads the markers (``complication_actions.held_antithrombotics``): the plan gives
nothing, a held complication order is not continued, and each held drug the patient took is
logged as a discharge hold (``DISCHARGE_BLEED_WITHHOLD_RULE``) that the discharge summary and
the discharge instructions state.
"""

from __future__ import annotations

import dataclasses
from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim import fired_counters
from clinosim.locale.i18n import t
from clinosim.modules._shared import COMPLICATION_TREATMENT_ORDER_ID_MARKER, DISCHARGE_BLEED_WITHHOLD_RULE
from clinosim.modules.clinical_course.complication_actions import complication_discharge_specs, held_antithrombotics
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.document.narrative import _hospital_course as hc
from clinosim.modules.document.narrative._safety_skips import progress_note_safety_skips
from clinosim.modules.document.narrative.context import _build_safety_skips
from clinosim.modules.document.narrative.renderers._resolvers import resolve_discharge_instructions
from clinosim.modules.document.narrative.renderers.section_builders.discharge_summary import compose_hospital_course
from clinosim.modules.order.stop_marker import (
    STOP_REASON_ANTITHROMBOTIC_PLAN,
    STOP_REASON_COMPLICATION_HOLD,
    stop_marker_order,
)
from clinosim.simulator.antithrombotic_plan import discharge_specs
from clinosim.simulator.discharge_rx import build_discharge_rx
from clinosim.types.complication_discharge import ComplicationDischargeEffects
from clinosim.types.encounter import Order, OrderStatus, OrderType
from tests.unit.modules.document.narrative.test_hospital_course_3246 import _ctx

pytestmark = pytest.mark.unit

_ADMIT = datetime(2026, 6, 15, 10, 0)
_ONSET = datetime(2026, 6, 21, 13, 0)
_DISCHARGE = datetime(2026, 6, 30, 11, 0)


@pytest.fixture(autouse=True)
def _charted_weight(monkeypatch: pytest.MonkeyPatch) -> None:
    """70 kg charted on the encounter: no edoxaban weight reduction."""
    monkeypatch.setattr(
        "clinosim.modules.population.encounter_anthropometry.encounter_weight_kg",
        lambda *args, **kwargs: 70.0,
    )


def _order(
    order_id: str, name: str, drug_id: str, at: datetime = datetime(2026, 6, 18, 13, 0), route: str = "PO"
) -> Order:
    return Order(
        order_id=order_id,
        route=route,
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name=name,
        drug_id=drug_id,
        status=OrderStatus.PLACED,
        ordered_datetime=at,
    )


def _marker(stopped: Order, reason: str = STOP_REASON_COMPLICATION_HOLD, at: datetime = _ONSET) -> Order:
    return stop_marker_order(
        stopped.display_name,
        stops_order_id=stopped.order_id,
        stop_reason=reason,
        encounter_id="E1",
        day=6,
        label="0",
        patient_id="P1",
        ordered_datetime=at,
        urgency="urgent",
        clinical_intent="",
        clinical_intent_ja="",
        id_drug=stopped.drug_id or "",
    )


# --- the stroke plan at discharge ---


@pytest.mark.parametrize("country", ["us", "japan"])
@pytest.mark.parametrize("af", [True, False])
def test_the_plan_gives_no_antithrombotic_after_the_bleed(patient_factory, country, af) -> None:
    protocol = load_disease_protocol("cerebral_infarction")
    plan = protocol.antithrombotic_plan
    patient = patient_factory(chronic_icds=["I48"] if af else [])

    def specs(block: str, hemorrhage: bool) -> list:
        return discharge_specs(
            patient,
            protocol,
            block,
            severity="mild",
            country_key=country,
            encounter_id="E1",
            prescribed=[],
            hemorrhage=hemorrhage,
        )

    before = specs(plan.anticoagulant_block if af else plan.antiplatelet_block, False)
    assert before, "without the bleed the plan gives its regimen"
    assert specs(plan.anticoagulant_block, True) == []
    assert specs(plan.antiplatelet_block, True) == []


# --- reading the stop markers ---


def test_the_held_antithrombotics_are_read_from_the_complication_hold_markers() -> None:
    edoxaban = _order("ORD-E1-ANTITHR-D2-Edoxaban", "Edoxaban", "edoxaban")
    aspirin = _order("ORD-E1-ANTITHR-D0-Aspirin-MAINT", "Aspirin", "aspirin")
    statin = _order("ORD-E1-ADM-M01", "Atorvastatin", "atorvastatin")
    orders = [aspirin, edoxaban, statin, _marker(aspirin, STOP_REASON_ANTITHROMBOTIC_PLAN, datetime(2026, 6, 17))]
    assert held_antithrombotics(orders) == [], "a stop of the plan's own course is not a bleed hold"
    orders += [_marker(edoxaban), _marker(statin)]
    assert held_antithrombotics(orders) == ["Edoxaban"], "only an antithrombotic, only a complication hold"


def test_a_drug_restarted_after_the_hold_is_not_held_at_discharge() -> None:
    aspirin = _order("ORD-E1-ANTITHR-D0-Aspirin-MAINT", "Aspirin", "aspirin")
    again = _order("ORD-E1-ANTITHR-D9-Aspirin", "Aspirin", "aspirin", datetime(2026, 6, 24, 10, 0))
    assert held_antithrombotics([aspirin, _marker(aspirin), again]) == []


def test_an_in_hospital_parenteral_anticoagulant_is_not_a_drug_to_restart_at_home() -> None:
    """A discharge prescription is oral only: a held heparin infusion is not named."""
    heparin = _order("ORD-E1-ACS-01", "Heparin", "heparin", route="IV")
    assert held_antithrombotics([heparin, _marker(heparin)]) == []


def test_a_hold_that_stopped_no_order_of_the_stay_is_not_read() -> None:
    """The planned prophylaxis a bleed holds before the enricher orders it names no order."""
    heparin = _order("ORD-E1-DVT-01", "Heparin", "heparin")
    marker = dataclasses.replace(_marker(heparin), stops_order_id="")
    assert held_antithrombotics([marker]) == []


# --- the anticoagulant a complication started ---


def _complication_heparin() -> Order:
    return _order(f"ORD-E1{COMPLICATION_TREATMENT_ORDER_ID_MARKER}D3-dvt-0-INFUSION", "Heparin", "heparin", route="IV")


def test_a_held_complication_anticoagulant_is_not_continued_at_discharge() -> None:
    heparin = _complication_heparin()
    running = complication_discharge_specs([heparin], "japan", discharge_datetime=_DISCHARGE, weight_kg=70.0)
    assert [s["drug_id"] for s in running] == ["edoxaban"], "a running one continues (Issue #3864)"
    held = complication_discharge_specs(
        [heparin, _marker(heparin)], "japan", discharge_datetime=_DISCHARGE, weight_kg=70.0
    )
    assert held == [], "the marker stopped it before the post-stay status flip"
    assert held_antithrombotics([heparin, _marker(heparin)]) == ["Heparin"], "its course would have continued"


# --- the discharge prescription and its hold record ---


def _stroke_rx(patient, held: tuple[str, ...], ordered: tuple[str, ...]):
    return build_discharge_rx(
        patient,
        "cerebral_infarction",
        load_disease_protocol("cerebral_infarction"),
        "PR-1",
        _ADMIT,
        np.random.default_rng(0),
        encounter_id="E1",
        country_key="japan",
        severity="mild",
        discharge_datetime=_DISCHARGE,
        ordered_drugs=ordered,
        complication_effects=ComplicationDischargeEffects(held_antithrombotics=held),
    )


def _classes_on(rx) -> set[str]:
    from clinosim.codes.drugs import drug_classes

    return {c for it in rx.items for c in drug_classes(str(it["drug_name"]))}


def test_the_discharge_after_the_bleed_has_no_antithrombotic_and_logs_each_held_drug(patient_factory) -> None:
    patient = patient_factory(chronic_icds=["I48"])
    fired_counters.reset()
    rx = _stroke_rx(patient, ("Edoxaban",), ("Aspirin", "Edoxaban", "Atorvastatin"))
    assert fired_counters.snapshot().get("discharge.hold.bleed") == 1
    fired_counters.reset()
    assert not {"anticoagulant", "antiplatelet"} & _classes_on(rx)
    holds = [e for e in patient.safety_skip_log if e.verdict.rule_id == DISCHARGE_BLEED_WITHHOLD_RULE]
    assert [(h.candidate_drug, h.candidate_drug_ja, h.event_type) for h in holds] == [
        ("Edoxaban", "エドキサバン", "hold")
    ]
    assert holds[0].active_conflict == t("order_intent.held_antithrombotic_not_restarted", "en")
    assert holds[0].active_conflict_ja == t("order_intent.held_antithrombotic_not_restarted", "ja")
    assert holds[0].timestamp == _DISCHARGE.isoformat()


def test_without_the_bleed_the_plan_regimen_is_prescribed(patient_factory) -> None:
    patient = patient_factory(chronic_icds=["I48"])
    rx = _stroke_rx(patient, (), ("Aspirin", "Edoxaban"))
    assert "anticoagulant" in _classes_on(rx)
    assert not [e for e in patient.safety_skip_log if e.verdict.rule_id == DISCHARGE_BLEED_WITHHOLD_RULE]


def test_a_held_home_medication_keeps_its_own_decision(patient_factory) -> None:
    """A home anticoagulant a bleed held has its own discharge decision (Issue #3896,
    ``held_anticoagulants``): the bleed withhold does not name it."""
    patient = patient_factory(current_meds=["Warfarin"])
    _stroke_rx(patient, ("Warfarin",), ("Warfarin",))
    assert not [e for e in patient.safety_skip_log if e.verdict.rule_id == DISCHARGE_BLEED_WITHHOLD_RULE]


# --- the discharge documents ---


def _skips(patient) -> list[dict]:
    return _build_safety_skips(patient, SimpleNamespace(encounter_id="E1"))


@pytest.mark.parametrize(("lang", "drug"), [("en", "Edoxaban"), ("ja", "エドキサバン")])
def test_the_discharge_summary_and_instructions_state_the_held_drug(patient_factory, lang, drug) -> None:
    patient = patient_factory(chronic_icds=["I48"])
    _stroke_rx(patient, ("Edoxaban",), ("Edoxaban",))
    ctx = _ctx(lang, safety_skips=_skips(patient))
    sentence, fact = hc.bleed_withheld_sentence(ctx)
    assert fact == "ctx.safety_skips"
    assert drug in sentence and sentence.count(drug) == 1
    course, facts = compose_hospital_course(ctx)
    assert sentence in course and "ctx.safety_skips" in facts
    instructions = resolve_discharge_instructions(ctx)
    assert drug in instructions["bleed_withheld"][lang]
    if lang == "ja":
        assert "Edoxaban" not in sentence + instructions["bleed_withheld"][lang]
    else:
        assert not any("぀" <= ch <= "ヿ" for ch in sentence + instructions["bleed_withheld"][lang])
    assert progress_note_safety_skips(_skips(patient)) == [], "a discharge decision, not an in-stay note"


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_without_a_held_drug_no_sentence_and_no_instruction(lang) -> None:
    other = {"considered": "Edoxaban", "event_type": "hold", "rule_id": "discharge-medication-hold"}
    ctx = _ctx(lang, safety_skips=[other])
    assert hc.bleed_withheld_sentence(ctx) == ("", "")
    assert "bleed_withheld" not in resolve_discharge_instructions(ctx)
