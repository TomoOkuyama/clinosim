"""The Plan of a visit after a renal withhold at discharge states the hold
(Issue #4331).

A visit in the next calendar year has a new profile whose safety-skip log
holds none of the stay's entries, so the hold of a drug the discharge withheld
for renal function was not stated anywhere (and the drug was renewed). The
held-medication record carries the logged reason (``reason_text`` /
``reason_text_ja``); an open renal hold that no log entry of the profile
states is read as an earlier encounter's hold, and the Plan says the hold
continues, with the clearance.
"""

from __future__ import annotations

from datetime import date

import pytest

from clinosim.modules.document.narrative.context import build_prior_safety_holds
from clinosim.modules.document.narrative.renderers.section_builders.outpatient_soap import build_outpatient_plan
from clinosim.modules.document.narrative.template_generator import TemplateNarrativeGenerator
from clinosim.types.patient import RENAL_HOLD_REASON
from tests.unit.modules.document.narrative.test_outpatient_soap_results_3231 import _ctx as _visit_ctx
from tests.unit.modules.document.narrative.test_outpatient_soap_results_3231 import _med

pytestmark = pytest.mark.unit

VISIT_DAY = date(2026, 3, 2)  # the visit date of ``_visit_ctx``


def _held(hold_end_date: date | None = None, reason: str = RENAL_HOLD_REASON) -> dict:
    return {
        "medication": {"drug_name": "Warfarin", "dose": "3mg", "route": "PO", "frequency": "daily"},
        "hold_date": "2026-01-23",
        "admission_date": "2025-12-31",
        "encounter_id": "ENC-STAY",
        "reason": reason,
        "reason_text": "renal function impairment (CrCl 8 mL/min, outside the label's use)",
        "reason_text_ja": "腎機能低下 (CCr 8 mL/分、添付文書上の投与対象外)",
        "hold_end_date": hold_end_date.isoformat() if hold_end_date else None,
        "outcome": "resumed" if hold_end_date else "",
    }


def _plan(lang: str, held: list[dict], *, at_start: bool = False, prescribed: bool = False) -> str:
    country = "JP" if lang == "ja" else "US"
    home = [_med("Amlodipine", "5mg"), *([_med("Warfarin", "3mg")] if at_start else [])]
    rx = [*home, *([_med("Warfarin", "3mg")] if prescribed and not at_start else [])]
    ctx = _visit_ctx(country, [{"code": "I48.91"}], meds=home, home=home, rx=rx)
    ctx.patient["held_medications"] = held
    ctx.prior_safety_holds = build_prior_safety_holds(ctx.patient, {"encounter_id": "ENC-T-3231"})
    return build_outpatient_plan(TemplateNarrativeGenerator(), ctx)[0]


def test_a_renal_hold_without_a_log_entry_is_an_earlier_hold() -> None:
    patient = {"held_medications": [_held()], "safety_skip_log": []}
    (hold,) = build_prior_safety_holds(patient, {"encounter_id": "ENC-OPD"})
    assert hold == {
        "drug": "Warfarin",
        "drug_ja": "",
        "reason": "renal function impairment (CrCl 8 mL/min, outside the label's use)",
        "reason_ja": "腎機能低下 (CCr 8 mL/分、添付文書上の投与対象外)",
        "hold_date": "2026-01-23",
        "admission_date": "",
        "discharged_on": "",
    }


def test_a_hold_the_log_states_is_not_repeated_and_a_protocol_hold_is_not_added() -> None:
    log_entry = {
        "event_type": "hold",
        "encounter_id": "ENC-STAY",
        "candidate_drug": "Warfarin",
        "active_conflict": "renal function impairment (CrCl 8 mL/min, outside the label's use)",
        "timestamp": "2026-01-23T11:00:00",
    }
    patient = {"held_medications": [_held()], "safety_skip_log": [log_entry]}
    assert len(build_prior_safety_holds(patient, {"encounter_id": "ENC-OPD"})) == 1
    protocol = {"held_medications": [_held(reason="hemorrhagic_stroke")], "safety_skip_log": []}
    assert build_prior_safety_holds(protocol, {"encounter_id": "ENC-OPD"}) == []


def test_the_plan_states_the_renal_hold_continues() -> None:
    plan = _plan("en", [_held()])
    assert (
        "Warfarin: held on 2026-01-23. Reason: renal function impairment (CrCl 8 mL/min, outside the label's use). "
        "Hold continued today." in plan
    )


def test_ja_plan_states_the_renal_hold_continues() -> None:
    plan = _plan("ja", [_held()])
    assert "2026-01-23 に保留。理由: 腎機能低下 (CCr 8 mL/分、添付文書上の投与対象外)。本日も保留を継続。" in plan


def test_the_visit_that_restarts_the_drug_states_the_restart() -> None:
    plan = _plan("en", [_held(hold_end_date=VISIT_DAY)], prescribed=True)
    assert "Warfarin: held on 2026-01-23. Reason: renal function impairment" in plan
    assert "Resumed on today's prescription" in plan


def test_a_visit_after_the_restart_no_longer_mentions_the_hold() -> None:
    plan = _plan("en", [_held(hold_end_date=date(2026, 2, 18))], at_start=True, prescribed=True)
    assert "Warfarin: held" not in plan
