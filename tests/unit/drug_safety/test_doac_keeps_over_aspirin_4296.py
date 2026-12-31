"""Issue #4296: one resolution of the DOAC + aspirin pair.

``doac-plus-aspirin`` states the class it keeps (``keeps``): when a DOAC is
started for a treatment course, the running aspirin is the drug that leaves
(2020 ACC expert consensus decision pathway: a patient on antiplatelet therapy
for primary prevention or more than 12 months from the last PCI or acute
coronary syndrome "can be treated with anticoagulation monotherapy"; with an
anticoagulant, clopidogrel is the recommended antiplatelet). The rule's other
antithrombotic pairs are unchanged: aspirin beside heparin is exempt, a P2Y12
inhibitor and warfarin name no kept side, and an aspirin order is still the
order avoided beside a running DOAC.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from clinosim.locale.i18n import t
from clinosim.modules import drug_safety

pytestmark = pytest.mark.unit


def test_the_rule_keeps_the_doac() -> None:
    assert drug_safety.rule_keeps()["doac-plus-aspirin"] == "anticoagulant.doac"
    # The discharge reconciliation list is unchanged: the complication's
    # anticoagulant replaces the antiplatelet there (discharge_rx), and an ACS
    # discharge keeps aspirin for the plan's short course.
    assert "doac-plus-aspirin" not in drug_safety.discharge_reconciliation_keeps()


@pytest.mark.parametrize("doac", ["Edoxaban", "Rivaroxaban 15mg PO BID", "Apixaban 5mg PO BID"])
def test_the_running_aspirin_yields_to_a_started_doac(doac: str) -> None:
    [(name, verdict)] = drug_safety.drugs_yielding_to(doac, ["Atorvastatin", "Aspirin 100mg PO daily"])
    assert name == "Aspirin 100mg PO daily"
    assert verdict.rule_id == "doac-plus-aspirin"


@pytest.mark.parametrize(
    ("candidate", "active"),
    [
        # Aspirin is not the kept side: an aspirin order beside a DOAC is the order avoided.
        ("Aspirin 100mg PO daily", ["Edoxaban"]),
        # Heparin with low-dose aspirin is exempt (Issue #3003).
        ("Heparin 80U/kg bolus then 18U/kg/h", ["Aspirin"]),
        # A P2Y12 inhibitor and warfarin are other rules, with no kept side.
        ("Edoxaban", ["Clopidogrel"]),
        ("Warfarin", ["Aspirin"]),
    ],
)
def test_nothing_else_yields(candidate: str, active: list[str]) -> None:
    assert drug_safety.drugs_yielding_to(candidate, active) == []


def test_the_stop_is_stated_with_its_reason() -> None:
    [(_, verdict)] = drug_safety.drugs_yielding_to("Edoxaban", ["Aspirin"])
    at = datetime(2026, 3, 28, 13, 0)
    entry = drug_safety.yield_stop_entry(
        verdict, encounter_id="E1", stopped="Aspirin", kept="Edoxaban", at=at, hospital_day=12
    )
    assert (entry.event_type, entry.candidate_drug, entry.candidate_drug_ja) == ("switch", "Aspirin", "アスピリン")
    assert entry.verdict.rule_id == "doac-plus-aspirin" and entry.stopped_on_day == 12
    assert entry.active_conflict == "anticoagulation with Edoxaban started as monotherapy"
    assert entry.active_conflict_ja == "エドキサバンによる抗凝固療法を単剤で開始したため"
    intent = drug_safety.yield_stop_intent("doac-plus-aspirin")
    assert t(f"order_intent.{intent}", "en", day=12, drug="Edoxaban") == (
        "Day 12: aspirin stopped because anticoagulation with Edoxaban was started"
    )
    assert t(f"order_intent.{intent}", "ja", day=12, drug="エドキサバン") == (
        "第12病日 エドキサバンによる抗凝固療法の開始に伴いアスピリンを中止"
    )


def _walk(node: object) -> list[object]:
    if isinstance(node, dict):
        return [node, *(x for v in node.values() for x in _walk(v))]
    if isinstance(node, list):
        return [x for v in node for x in _walk(v)]
    return [node]


def test_no_acs_plan_protocol_starts_a_doac() -> None:
    """The yield is never inside the ACS triple-therapy plan, which keeps aspirin for a short
    course beside an anticoagulant the patient already takes: a DOAC makes aspirin leave only as
    the order placed, and no protocol with ``acs_antithrombotic_plan`` names a DOAC or a
    thromboembolism treatment anywhere (drug blocks, complications, course archetypes)."""
    from clinosim.modules.disease.protocol import load_all_disease_protocols

    plan = {d: p for d, p in load_all_disease_protocols().items() if p.acs_antithrombotic_plan}
    assert plan, "the guard must see the ACS protocol"
    for disease_id, protocol in plan.items():
        for node in _walk(protocol.model_dump()):
            if isinstance(node, dict):
                name = str(node.get("drug_id") or node.get("drug_name") or "")
                assert "anticoagulant.doac" not in drug_safety.resolve_classes(name), f"{disease_id}: {name}"
            elif isinstance(node, str):
                assert not node.startswith("start_anticoagulation"), disease_id
