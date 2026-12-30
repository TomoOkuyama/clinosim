"""The Plan of the visit that restarts a drug held for acute kidney injury
states the creatinine the restart was based on; an NSAID held for it is stated
as stopped (Issue #4350).
"""

from __future__ import annotations

from datetime import date

import pytest

from clinosim.modules.document.narrative.context import build_prior_safety_holds
from clinosim.modules.document.narrative.renderers.section_builders.outpatient_soap import build_outpatient_plan
from clinosim.modules.document.narrative.template_generator import TemplateNarrativeGenerator
from clinosim.types.patient import AKI_HOLD_REASON
from tests.unit.modules.document.narrative.test_outpatient_soap_results_3231 import _ctx as _visit_ctx
from tests.unit.modules.document.narrative.test_outpatient_soap_results_3231 import _lab, _med

pytestmark = pytest.mark.unit

VISIT_DAY = date(2026, 3, 2)  # the visit date of ``_visit_ctx``
HELD_ON = "2026-02-15"
AKI_REASON_EN = "acute kidney injury (nephrotoxic or renally cleared drug held, KDIGO 2012)"
AKI_REASON_JA = "急性腎障害 (腎毒性または腎排泄性の薬剤、KDIGO 2012)"


def _held(drug: str, reason: str = "acute_kidney_injury", resumed: float | None = None) -> dict:
    return {
        "medication": {"drug_name": drug, "dose": "500mg", "route": "PO", "frequency": "daily"},
        "hold_date": HELD_ON,
        "admission_date": "2026-02-08",
        "encounter_id": "ENC-STAY",
        "reason": reason,
        "reason_text": AKI_REASON_EN if reason == AKI_HOLD_REASON else "",
        "reason_text_ja": AKI_REASON_JA if reason == AKI_HOLD_REASON else "",
        "hold_end_date": VISIT_DAY.isoformat() if resumed is not None else None,
        "outcome": "resumed" if resumed is not None else "",
        "baseline_creatinine": 1.4,
        "resumed_creatinine": resumed,
    }


def _log(drug: str) -> dict:
    return {
        "event_type": "hold",
        "encounter_id": "ENC-STAY",
        "candidate_drug": drug,
        "active_conflict": AKI_REASON_EN,
        "active_conflict_ja": AKI_REASON_JA,
        "timestamp": f"{HELD_ON}T11:00:00",
    }


def _plan(lang: str, held: list[dict], log: list[dict], prescribed: list[str], creatinine: float | None = None) -> str:
    country = "JP" if lang == "ja" else "US"
    home = [_med("Amlodipine", "5mg")]
    rx = [*home, *[_med(d, "500mg") for d in prescribed]]
    labs = [_lab("Creatinine", creatinine, "mg/dL")] if creatinine is not None else None
    ctx = _visit_ctx(country, [{"code": "E11.9"}], labs, meds=home, home=home, rx=rx)
    ctx.patient["held_medications"] = held
    ctx.patient["safety_skip_log"] = log
    ctx.prior_safety_holds = build_prior_safety_holds(ctx.patient, {"encounter_id": "ENC-T-3231"})
    return build_outpatient_plan(TemplateNarrativeGenerator(), ctx)[0]


def test_the_restart_states_the_creatinine_it_was_based_on() -> None:
    plan = _plan("en", [_held("Metformin", resumed=1.1)], [_log("Metformin")], ["Metformin"], creatinine=1.1)
    assert f"Metformin: held on {HELD_ON}. Reason: {AKI_REASON_EN}. Resumed on today's prescription." in plan
    assert (
        "Creatinine today 1.10 mg/dL, below 1.5 times the lowest value of the admission (1.40 mg/dL): "
        "the acute kidney injury criteria are no longer met." in plan
    )


def test_ja_restart_states_the_creatinine_it_was_based_on() -> None:
    plan = _plan("ja", [_held("Metformin", resumed=1.1)], [_log("Metformin")], ["Metformin"], creatinine=1.1)
    assert "本日の処方で再開。本日のクレアチニン 1.10 mg/dL は入院中の最低値 1.40 mg/dL の 1.5 倍未満" in plan
    assert "creatinine" not in plan.lower()


def test_a_creatinine_not_yet_reported_states_the_value_below_which_it_restarts() -> None:
    """The visit's creatinine is reported after the note: the Plan states the
    restart's criterion (1.5 x 1.40 = 2.10 mg/dL), not a value it cannot know."""
    plan = _plan("en", [_held("Metformin", resumed=1.1)], [_log("Metformin")], ["Metformin"])
    assert (
        "The restart applies once the creatinine drawn today is reported below 2.10 mg/dL "
        "(1.5 times the lowest value of the admission, 1.40 mg/dL)" in plan
    )
    assert "1.10" not in plan
    ja = _plan("ja", [_held("Metformin", resumed=1.1)], [_log("Metformin")], ["Metformin"])
    assert "本日採血のクレアチニンが 2.10 mg/dL 未満 (入院中の最低値 1.40 mg/dL の 1.5 倍未満) であれば" in ja


def test_a_held_nsaid_is_stated_as_stopped() -> None:
    plan = _plan("en", [_held("Ibuprofen")], [_log("Ibuprofen")], [])
    assert f"Ibuprofen: stopped on {HELD_ON}. Reason: {AKI_REASON_EN}. Remains stopped (not restarted)." in plan
    assert "hold continued" not in plan
    ja = _plan("ja", [_held("Ibuprofen")], [_log("Ibuprofen")], [])
    assert "。再開せず中止を継続。" in ja


def test_a_hold_not_yet_recovered_continues_without_a_value() -> None:
    plan = _plan("en", [_held("Metformin")], [_log("Metformin")], [])
    assert f"Metformin: held on {HELD_ON}. Reason: {AKI_REASON_EN}. Hold continued today." in plan
    assert "Creatinine today" not in plan and "The restart applies" not in plan


def test_an_aki_course_hold_without_a_log_entry_is_stated() -> None:
    held = [_held("Hydrochlorothiazide", reason=AKI_HOLD_REASON, resumed=1.0), _held("Ibuprofen", AKI_HOLD_REASON)]
    plan = _plan("en", held, [], ["Hydrochlorothiazide"], creatinine=1.0)
    assert f"Hydrochlorothiazide: held on {HELD_ON}. Reason: {AKI_REASON_EN}. Resumed on today's prescription." in plan
    assert "Creatinine today 1.00 mg/dL" in plan
    assert f"Ibuprofen: stopped on {HELD_ON}. Reason: {AKI_REASON_EN}. Remains stopped (not restarted)." in plan


def test_a_timed_restart_states_no_creatinine() -> None:
    held = [
        {**_held("Apixaban", reason="hemorrhagic_stroke"), "hold_end_date": VISIT_DAY.isoformat(), "outcome": "resumed"}
    ]
    plan = _plan("en", held, [_log("Apixaban")], ["Apixaban"], creatinine=1.0)
    assert "Resumed on today's prescription" in plan
    assert "Creatinine today" not in plan and "The restart applies" not in plan
