"""Issue #4258: an admission anticoagulant is ordered and the home NSAID is held.

The admission drug-safety gate rejected a therapeutic anticoagulant ordered on
admission (heparin and warfarin for a pulmonary embolism, enoxaparin 1 mg/kg)
because the patient took an NSAID at home (``anticoagulant-plus-nsaid``), and
the home NSAID was continued: the embolism went untreated. The rule keeps the
anticoagulant (``keeps``, Issue #4249), as the day loop, the complication
treatment and the discharge prescription already do. At admission the home
NSAID is now held: its continuation order is not placed and the hold is logged
with the rule's reason, like the other admission holds. The VTE prophylaxis a
protocol orders on admission (enoxaparin 2000 IU SC daily for a hip fracture)
is resolved the same way: the US enoxaparin label tells to discontinue NSAIDs
before starting it, and the discharge prescription of those stays already kept
the enoxaparin and dropped the NSAID.
"""

from __future__ import annotations

from datetime import datetime

import numpy as np
import pytest

from clinosim.modules.document.narrative._safety_skips import safety_skip_line
from clinosim.modules.document.narrative.context import _build_safety_skips
from clinosim.modules.order.engine import protocol_medication_orders
from clinosim.simulator.medication_pipeline import (
    _generate_home_medication_orders,
    apply_drug_safety_gate_to_admission_orders,
    reconcile_home_and_admission_orders,
)
from clinosim.types.encounter import Order

pytestmark = pytest.mark.unit

_ADMIT = datetime(2026, 3, 2, 10, 0)
_ENC = "ENC-1"


def _protocol_orders(country: str, *specs: dict) -> list[Order]:
    out: list[Order] = []
    for i, spec in enumerate(specs):
        out += protocol_medication_orders(
            spec,
            order_id=f"ORD-{_ENC}-ADM-M{i + 1:02d}",
            encounter_id=_ENC,
            patient_id="POP-000001",
            country=country,
            ordered_datetime=_ADMIT,
            ordered_by="PR-1",
        )
    return out


def _admit(patient, country: str, *specs: dict) -> list[Order]:
    """Admission step 4: the home-medication orders, the gate and the reconciliation."""
    admission = _protocol_orders(country, *specs)
    home, _ = _generate_home_medication_orders(
        patient,
        _ENC,
        _ADMIT,
        "PR-1",
        np.random.default_rng(0),
        state=None,
        disease_id="pulmonary_embolism",
        country_key="us",
    )
    gated = apply_drug_safety_gate_to_admission_orders(
        [*admission, *home], patient, _ENC, _ADMIT, "PR-1", country=country
    )
    return reconcile_home_and_admission_orders(
        gated, {o.order_id for o in home}, country, patient=patient, admission_datetime=_ADMIT
    )


def _names(orders: list[Order]) -> list[str]:
    return [o.display_name for o in orders]


_HEPARIN_JP = {"drug_id": "heparin", "dose": "80 units/kg IV bolus then 18 units/kg/h IV drip"}
_WARFARIN_JP = {"drug_id": "warfarin", "dose": "Start 3-5mg PO daily"}
_ENOXAPARIN_TREATMENT = {"drug_id": "enoxaparin", "dose": "1mg/kg SC q12h"}


def test_home_nsaid_generates_a_continuation_order(patient_factory) -> None:
    """The home-medication generation itself continues the NSAID; the gate decides."""
    p = patient_factory(current_meds=["Celecoxib"], chronic_icds=["M17"])
    home, _ = _generate_home_medication_orders(p, _ENC, _ADMIT, "PR-1", np.random.default_rng(0), country_key="us")
    assert _names(home) == ["Celecoxib"]


def test_therapeutic_heparin_and_warfarin_are_ordered_and_the_home_nsaid_is_held(patient_factory) -> None:
    p = patient_factory(current_meds=["Celecoxib", "Amlodipine"], chronic_icds=["M17", "I10"])
    orders = _admit(p, "JP", _HEPARIN_JP, _WARFARIN_JP)
    names = _names(orders)
    assert names.count("Heparin") == 2  # the bolus and the infusion it runs on into
    assert "Warfarin" in names and "Amlodipine" in names
    assert "Celecoxib" not in names
    assert not any("-SUB-" in o.order_id for o in orders)
    (hold,) = p.safety_skip_log
    assert (hold.event_type, hold.candidate_drug, hold.candidate_drug_ja) == ("hold", "Celecoxib", "セレコキシブ")
    assert hold.encounter_id == _ENC and hold.timestamp == _ADMIT.isoformat()
    assert hold.stopped_on_day is None and hold.substituted_with is None
    assert hold.verdict.rule_id == "anticoagulant-plus-nsaid"
    assert "Heparin" in hold.active_conflict and "ヘパリン" in hold.active_conflict_ja


def test_the_hold_reads_as_an_admission_hold_in_both_languages(patient_factory) -> None:
    p = patient_factory(current_meds=["Celecoxib"], chronic_icds=["M17"])
    _admit(p, "JP", _HEPARIN_JP)
    (skip,) = _build_safety_skips(p, {"encounter_id": _ENC})
    assert safety_skip_line(skip, "en", prefix="safety_skips") == (
        "- Celecoxib was held during this admission because of anticoagulation with Heparin started."
    )
    assert safety_skip_line(skip, "ja", prefix="safety_skips") == (
        "・セレコキシブ：今回入院中は保留（ヘパリンによる抗凝固療法を開始したため）。"
    )


def test_weight_based_enoxaparin_is_a_treatment_course(patient_factory) -> None:
    p = patient_factory(current_meds=["Celecoxib"], chronic_icds=["M17"])
    orders = _admit(p, "US", _ENOXAPARIN_TREATMENT)
    assert _names(orders) == ["Enoxaparin"]
    assert [(e.event_type, e.candidate_drug) for e in p.safety_skip_log] == [("hold", "Celecoxib")]


def test_a_protocol_prophylactic_dose_is_ordered_and_the_nsaid_held(patient_factory) -> None:
    """The hip fracture's first-line enoxaparin prophylaxis beside a home celecoxib."""
    p = patient_factory(current_meds=["Celecoxib"], chronic_icds=["M17"])
    orders = _admit(p, "JP", {"drug_id": "enoxaparin", "dose": "2000IU SC daily", "note": "DVT prophylaxis"})
    assert _names(orders) == ["Enoxaparin"]
    (hold,) = p.safety_skip_log
    assert (hold.event_type, hold.candidate_drug) == ("hold", "Celecoxib")
    assert "Enoxaparin" in hold.active_conflict and "エノキサパリン" in hold.active_conflict_ja


def test_the_nsaid_is_not_held_when_the_anticoagulant_is_rejected_for_another_rule(patient_factory) -> None:
    """Heparin beside a home low-molecular-weight heparin is rejected
    (``heparin-plus-heparin``); nothing is kept, so the NSAID is not held."""
    p = patient_factory(current_meds=["Celecoxib", "Enoxaparin"], chronic_icds=["M17"])
    orders = _admit(p, "JP", _HEPARIN_JP)
    assert "Heparin" not in _names(orders) and "Celecoxib" in _names(orders)
    assert [e.event_type for e in p.safety_skip_log] == ["avoid"]
    assert p.safety_skip_log[0].verdict.rule_id == "heparin-plus-heparin"


def test_home_aspirin_is_not_held(patient_factory) -> None:
    """Low-dose aspirin is exempt from the rule beside heparin (Issue #3003)."""
    p = patient_factory(current_meds=["Aspirin"], chronic_icds=["I25.10"])
    orders = _admit(p, "JP", _HEPARIN_JP)
    assert "Aspirin" in _names(orders) and p.safety_skip_log == []


def test_an_admission_nsaid_beside_the_admission_anticoagulant_is_still_avoided(patient_factory) -> None:
    """The NSAID is the side that leaves: an NSAID ordered on admission beside
    the admission heparin is avoided, as before."""
    p = patient_factory(current_meds=[], chronic_icds=[])
    orders = _admit(p, "JP", _HEPARIN_JP, {"drug_id": "loxoprofen", "dose": "60mg PO tid"})
    assert "Loxoprofen" not in _names(orders)
    (skip,) = p.safety_skip_log
    assert (skip.event_type, skip.candidate_drug) == ("avoid", "Loxoprofen")
