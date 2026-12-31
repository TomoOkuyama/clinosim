"""The treatment / stop step of a complication is handler 20 of the complication action registry
(Issue #4185, AD-72; the behavior of Issues #3864, #3896, #3960, #3972, #4088 and #4104).

The handler runs a complication's stop actions, then its treatment actions (therapeutic
anticoagulation with a heparin lead-in to an oral agent, the IV PPI with its oral step-down, the
oral C. difficile regimen), then the intracranial-hemorrhage withhold, acting on the stay only
through the ``ComplicationActionContext``. These tests run it over a fake context and pin what the
day loop did before the move: nothing while a bleed is active (the withhold is logged) or while a
therapeutic anticoagulant runs, an entry the creatinine clearance avoids is passed over without a
gate call, the lead-in and step-down order ids, times and counters, the NSAID switch, the
withhold of a principal intracranial hemorrhage, and the conditional weight read. The stay-level
behavior is pinned by ``tests/unit/simulator/test_complication_treatment_3864.py`` and the
byte-identity by ``scripts/refactor-diff.sh``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import pytest

from clinosim import fired_counters
from clinosim.codes.drugs import is_same_drug
from clinosim.modules.clinical_course.complication_actions import record_stay_bleed_hold
from clinosim.modules.clinical_course.complication_handlers import (
    COMPLICATION_ACTION_HANDLERS,
    run_complication_handlers,
)
from clinosim.modules.clinical_course.complication_handlers.context import (
    TREATMENT_ORDER,
    ComplicationActionContext,
    ComplicationActionEvent,
)
from clinosim.modules.order.stop_marker import is_stop_marker, stopped_drug
from clinosim.types.complication_discharge import StayBleedHold
from clinosim.types.encounter import Order, OrderResult, OrderStatus, OrderType
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit

_ADMIT = datetime(2026, 6, 18, 9, 0)
_DAY = 4
_ONSET = (_ADMIT + timedelta(days=_DAY)).replace(hour=12)
_WHEN = _ONSET.replace(hour=13)  # complication_actions.yaml order_hour
_DVT = {"name": "dvt", "actions": ["start_anticoagulation"]}
_GI = {"name": "gi_bleeding", "actions": ["hold_anticoagulation", "IV_PPI", "GI_consult"]}


@dataclass
class _FakeContext:
    """A stay seen through the context; ``reject`` names drugs the fake drug-safety gate rules out."""

    orders: list[Order] = field(default_factory=list)
    is_intubated: bool = False
    encounter_id: str = "E1"
    patient_id: str = "P1"
    country: str = "us"
    attending_id: str = "DR1"
    admission_datetime: datetime = _ADMIT
    patient: PatientProfile = field(
        default_factory=lambda: PatientProfile(patient_id="P1", age=70, sex="M", weight_kg=70.0, height_cm=170.0)
    )
    lab_results: list[OrderResult] = field(default_factory=list)
    active_complications: set[str] = field(default_factory=set)
    principal_icd_code: str = ""
    is_dvt_prophylaxis_planned: bool = False
    protocol_drugs: dict[str, Any] = field(default_factory=dict)
    crcl: float | None = 80.0
    weight_kg: float = 70.0
    reject: tuple[str, ...] = ()
    calls: list[tuple[Any, ...]] = field(default_factory=list)
    skips: list[Any] = field(default_factory=list)
    bleed_hold: StayBleedHold | None = None  # Issue #4457

    def is_still_running(self, drug: str) -> bool:
        running = False
        for order in self.orders:
            if order.order_type != OrderType.MEDICATION or order.status != OrderStatus.PLACED:
                continue
            name = order.display_name or ""
            if is_stop_marker(name):
                running = running and not is_same_drug(stopped_drug(name), drug)
            elif is_same_drug(order.drug_id or name, drug):
                running = True
        return running

    def decide_doses_at_placement(self, orders: list[Order]) -> None:
        self.calls.append(("decide_doses_at_placement", [o.order_id for o in orders]))

    def is_running(self, drug: str) -> bool:
        return any(
            o.status == OrderStatus.PLACED and is_same_drug(o.drug_id or o.display_name, drug) for o in self.orders
        )

    def running_medication_names(self) -> list[str]:
        return [
            o.display_name
            for o in self.orders
            if o.order_type == OrderType.MEDICATION
            and not is_stop_marker(o)
            and self.is_still_running(o.drug_id or o.display_name)
        ]

    def gate_medication_orders(self, orders: list[Order], at: datetime, accepted: list[str]) -> list[Order]:
        raise AssertionError("the treatment step gates against its own active list")

    def gate_medication_orders_against(self, orders: list[Order], at: datetime, active: list[str]) -> list[Order]:
        self.calls.append(("gate", [o.drug_id for o in orders], at, list(active)))
        return [o for o in orders if o.drug_id not in self.reject]

    def chart(self, orders: list[Order]) -> None:
        self.calls.append(("chart", [o.order_id for o in orders]))

    def creatinine_clearance(self, at: datetime) -> float | None:
        self.calls.append(("creatinine_clearance", at))
        return self.crcl

    def encounter_weight_kg(self) -> float:
        self.calls.append(("encounter_weight_kg",))
        return self.weight_kg

    def log_safety_skip(self, entry: Any) -> None:
        self.skips.append(entry)

    def record_bleed_hold(self, stop_action: str, at: datetime) -> None:
        self.bleed_hold = record_stay_bleed_hold(self.bleed_hold, stop_action, at)

    # the rest of the Protocol, unused here
    def is_airway_escalation_allowed(self) -> bool:
        return True

    def start_oxygen_support(self, kind: str, at: datetime) -> None: ...

    def secure_airway(self, at: datetime) -> None: ...

    def trigger_icu(self, day: int) -> None: ...


def _event(entry: dict[str, Any]) -> ComplicationActionEvent:
    return ComplicationActionEvent(entry=dict(entry), onset_datetime=_ONSET, day=_DAY)


def _treatment():  # type: ignore[no-untyped-def]
    (handler,) = (h for h in COMPLICATION_ACTION_HANDLERS if h.kind == "treatment")
    return handler


def _med(name: str, drug_id: str, order_id: str) -> Order:
    return Order(
        order_id=order_id,
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name=name,
        drug_id=drug_id,
        status=OrderStatus.PLACED,
        ordered_datetime=_ADMIT,
    )


def _delta(before: dict[str, int], path: str) -> int:
    return fired_counters.snapshot().get(path, 0) - before.get(path, 0)


def _gates(ctx: _FakeContext) -> list[tuple[Any, ...]]:
    return [c for c in ctx.calls if c[0] == "gate"]


def test_the_fake_context_satisfies_the_protocol() -> None:
    ctx: ComplicationActionContext = _FakeContext()
    assert ctx.creatinine_clearance(_WHEN) == 80.0 and ctx.encounter_weight_kg() == 70.0
    assert ctx.principal_icd_code == "" and ctx.active_complications == set()


def test_the_treatment_step_is_handler_20_between_the_antibiotic_and_the_others() -> None:
    assert [(h.kind, h.order) for h in COMPLICATION_ACTION_HANDLERS] == [
        ("antibiotic", 10),
        ("treatment", TREATMENT_ORDER),
        ("niv", 30),
        ("airway", 40),
        ("icu_transfer", 50),
        ("aki_drug_cancellation", 60),
    ]
    handler = _treatment()
    assert handler.applies(_DVT) and handler.applies(_GI)
    assert handler.applies({"name": "c_diff_colitis", "actions": ["stop_offending_antibiotic_if_possible"]})
    assert handler.applies({"name": "pulmonary_embolism", "actions": ["start_anticoagulation_cautiously"]})
    assert not handler.applies({"name": "aspiration_pneumonia", "actions": ["start_antibiotic", "icu_transfer"]})


def test_no_anticoagulant_while_a_bleed_is_active_and_the_withhold_is_logged() -> None:
    before = fired_counters.snapshot()
    ctx = _FakeContext(active_complications={"gi_bleeding"})
    _treatment().run(_event(_DVT), ctx)
    assert ctx.orders == [] and ctx.calls == []
    (entry,) = ctx.skips
    assert (entry.event_type, entry.candidate_drug, entry.stopped_on_day) == ("hold", "Rivaroxaban", None)
    assert _delta(before, "complication.treatment.withheld_for_bleeding") == 1
    assert _delta(before, "complication.treatment.start_anticoagulation") == 0


def test_a_running_therapeutic_anticoagulant_is_not_doubled() -> None:
    ctx = _FakeContext(orders=[_med("Apixaban", "apixaban", "ORD-E1-HM-01")])
    _treatment().run(_event(_DVT), ctx)
    assert [o.order_id for o in ctx.orders] == ["ORD-E1-HM-01"]
    assert ctx.calls == [] and ctx.skips == []


def test_an_entry_the_clearance_avoids_is_passed_over_without_a_gate_call() -> None:
    before = fired_counters.snapshot()
    ctx = _FakeContext(crcl=14.0)  # rivaroxaban: eGFR_below_30 avoid
    _treatment().run(_event(_DVT), ctx)
    assert {o.drug_id for o in ctx.orders} == {"heparin"}
    assert all(o.renal_crcl_ml_per_minute == 14.0 for o in ctx.orders)
    assert all(o.order_id.startswith("ORD-E1-COMPTX-D4-dvt-") for o in ctx.orders)
    assert [g[1][0] for g in _gates(ctx)] == ["heparin"]
    assert ctx.calls[0] == ("creatinine_clearance", _WHEN)
    assert ("encounter_weight_kg",) not in ctx.calls  # no US candidate has a dose-reduction rule
    assert ctx.calls[-1] == ("chart", [o.order_id for o in ctx.orders])
    assert _delta(before, "complication.treatment.start_anticoagulation") == 1


def test_the_us_oral_anticoagulant_is_ordered_at_onset() -> None:
    ctx = _FakeContext()
    _treatment().run(_event(_DVT), ctx)
    order, _later = ctx.orders  # Issue #4899: the 20 mg phase is an order of its own
    assert (order.drug_id, order.ordered_datetime, order.ordered_by, order.urgency) == (
        "rivaroxaban",
        _WHEN,
        "DR1",
        "urgent",
    )
    assert order.order_id == "ORD-E1-COMPTX-D4-dvt-0"
    assert order.clinical_intent.startswith("Day 4: ")


def test_the_japan_lead_in_switches_to_edoxaban_four_hours_after_the_infusion() -> None:
    before = fired_counters.snapshot()
    ctx = _FakeContext(country="japan")
    _treatment().run(_event(_DVT), ctx)
    bolus, infusion, oral = ctx.orders
    assert (bolus.drug_id, bolus.single_dose) == ("heparin", True)
    assert (infusion.drug_id, infusion.duration_days) == ("heparin", 5)
    assert infusion.administration_end == _WHEN + timedelta(days=5)
    assert (oral.drug_id, oral.dose_quantity) == ("edoxaban", 60.0)
    assert oral.administration_start == _WHEN + timedelta(days=5, hours=4) and oral.first_dose_at_start
    assert oral.order_id == "ORD-E1-COMPTX-D4-dvt-1"
    assert ("encounter_weight_kg",) in ctx.calls  # edoxaban has a dose-reduction rule
    first, second = _gates(ctx)
    assert first[1] == ["heparin", "heparin"] and second[1] == ["edoxaban"]
    assert second[3][-2:] == [bolus.display_name, infusion.display_name]
    assert _delta(before, "complication.treatment.lead_in_to_oral") == 1


def test_the_japan_lead_in_keeps_the_heparin_when_the_gate_rules_the_oral_agent_out() -> None:
    before = fired_counters.snapshot()
    ctx = _FakeContext(country="japan", reject=("edoxaban",))
    _treatment().run(_event(_DVT), ctx)
    assert [o.drug_id for o in ctx.orders] == ["heparin", "heparin"]
    assert all(o.administration_end is None for o in ctx.orders)
    assert _delta(before, "complication.treatment.lead_in_to_oral") == 0


@pytest.mark.parametrize("country", ["us", "japan"])
def test_the_iv_ppi_steps_down_to_the_oral_ppi_at_the_end_of_the_course(country: str) -> None:
    before = fired_counters.snapshot()
    ctx = _FakeContext(country=country)
    _treatment().run(_event(_GI), ctx)
    bolus, infusion, oral = ctx.orders
    assert bolus.single_dose and infusion.administration_end == _WHEN + timedelta(days=3)
    assert oral.administration_start == _WHEN + timedelta(days=3) and oral.first_dose_at_start
    assert oral.duration_days == 11 and oral.route == "PO"
    assert oral.order_id == "ORD-E1-COMPTX-D4-gi-bleeding-1"
    assert "_step_down" not in oral.clinical_intent and oral.clinical_intent != bolus.clinical_intent
    assert _delta(before, "complication.treatment.step_down_built") == 1
    assert _delta(before, "complication.treatment.step_down_switch") == 1
    assert _delta(before, "complication.treatment.IV_PPI") == 1


def test_a_bleed_stops_the_running_anticoagulant_before_the_ppi() -> None:
    ctx = _FakeContext(orders=[_med("Apixaban", "apixaban", "ORD-E1-HM-01")])
    _treatment().run(_event(_GI), ctx)
    marker = ctx.orders[1]
    assert marker.display_name == "DISCONTINUE: Apixaban"
    assert [o.order_id for o in ctx.orders[2:]][0].startswith("ORD-E1-COMPTX-D4-gi-bleeding-")
    assert "Apixaban" not in _gates(ctx)[0][3]  # the stopped drug no longer runs for the gate


def test_a_running_nsaid_is_stopped_when_the_anticoagulant_is_ordered() -> None:
    before = fired_counters.snapshot()
    ctx = _FakeContext(orders=[_med("Naproxen", "naproxen", "ORD-E1-ADM-M01")])
    _treatment().run(_event(_DVT), ctx)
    _, marker, rivaroxaban, _later = ctx.orders  # the marker is placed before the anticoagulant
    assert rivaroxaban.drug_id == "rivaroxaban"
    assert (marker.order_id, marker.display_name) == ("ORD-E1-STOP-D4-COMPHOLD-0-naproxen", "DISCONTINUE: Naproxen")
    assert _gates(ctx)[0][3] == []  # the NSAID does not count as active for the gate
    (entry,) = ctx.skips
    assert (entry.event_type, entry.verdict.rule_id, entry.stopped_on_day) == ("switch", "anticoagulant-plus-nsaid", 5)
    assert _delta(before, "complication.stop.nsaid_for_anticoagulation") == 1
    assert _delta(before, "stop_marker.complication_treatment.nsaid_named") == 1


def test_a_principal_intracranial_hemorrhage_withholds_the_declared_anticoagulation() -> None:
    before = fired_counters.snapshot()
    ctx = _FakeContext(principal_icd_code="I61.9")
    _treatment().run(_event({"name": "pulmonary_embolism", "actions": ["start_anticoagulation_cautiously"]}), ctx)
    assert ctx.orders == []
    (entry,) = ctx.skips
    assert (entry.event_type, entry.stopped_on_day) == ("hold", 5)
    assert _delta(before, "complication.treatment.withheld_for_intracranial_hemorrhage") == 1
    ctx = _FakeContext(principal_icd_code="I63.9")  # an ischemic stroke withholds nothing
    _treatment().run(_event({"name": "pulmonary_embolism", "actions": ["start_anticoagulation_cautiously"]}), ctx)
    assert ctx.skips == []


def test_the_registry_runs_the_treatment_step_after_the_antibiotic() -> None:
    ctx = _FakeContext()
    run_complication_handlers(_event({"name": "dvt", "actions": ["start_anticoagulation", "icu_transfer"]}), ctx)
    assert [o.drug_id for o in ctx.orders] == ["rivaroxaban", "rivaroxaban"]  # the two phases
